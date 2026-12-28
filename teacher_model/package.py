"""Join the 7B base and ATHENA's trained adapter into one model file, ready to share. Standard library only, except --try.

The adapter only changes some rows of the output layer. Those rows are re-encoded in place, so every other byte stays
the same as in the verified base file. Run it on a PC that has the base model:

    python -m teacher_model.package qwen2.5-coder-7b-instruct-q4_k_m.gguf --try
"""
import argparse
from array import array
import ast
import hashlib
import json
from math import sqrt
from operator import mul
import os
from pathlib import Path
import shutil
import struct
import sys
import zipfile
from .download import CHUNK, NAME as BASE_NAME, SHA, SIZE, URL

HERE = Path(__file__).resolve().parent
ADAPTER = HERE/"harness/policy_v2.npz"
NAME = "athena-teacher-7b-q4_k_m.gguf"
Q6_K, BLOCK, BYTES = 14, 256, 210  # One Q6_K block packs 256 weights in 210 bytes.
SCALARS = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}  # GGUF value type: size in bytes.
LARGEST_ERROR = 0.02  # Re-encoding may add at most 2% rounding error to a row.


def decode(raw):
    """Turn packed Q6_K blocks into weights."""
    values = []
    for at in range(0, len(raw), BYTES):
        low, high = raw[at:at+128], raw[at+128:at+192]
        scales = struct.unpack_from("<16b", raw, at+192); step = struct.unpack_from("<e", raw, at+208)[0]
        for i in range(BLOCK):
            half, part, k = i//128, i%128//32, i%32
            q = (low[half*64+part%2*32+k] >> (4 if part > 1 else 0)) & 15 | ((high[half*32+k] >> 2*part) & 3) << 4
            values.append(step*scales[i//16]*(q-32))
    return values


def best_scale(group):
    """Find the step that loses least when 16 weights are rounded to whole numbers from -32 to 31."""
    peak = max(group, key=abs)
    if not peak: return 0.0
    best = (float("inf"), 0.0)
    for reach in range(-36, -27):
        scale = peak/reach
        q = [max(-32, min(31, round(v/scale))) for v in group]
        size = sum(n*n for n in q)
        if size: scale = sum(map(mul, group, q))/size
        best = min(best, (sum((v-scale*n)**2 for v, n in zip(group, q)), scale))
    return best[1]


def encode(values):
    """Pack weights as Q6_K blocks."""
    raw = bytearray()
    for at in range(0, len(values), BLOCK):
        block = values[at:at+BLOCK]
        wanted = [best_scale(block[i:i+16]) for i in range(0, BLOCK, 16)]
        packed = struct.pack("<e", max(map(abs, wanted))/127); step = struct.unpack("<e", packed)[0]
        scales = [max(-128, min(127, round(s/step))) if step else 0 for s in wanted]
        low, high = bytearray(128), bytearray(64)
        for i, value in enumerate(block):
            scale = step*scales[i//16]
            q = max(-32, min(31, round(value/scale)))+32 if scale else 32
            half, part, k = i//128, i%128//32, i%32
            low[half*64+part%2*32+k] |= (q & 15) << (4 if part > 1 else 0)
            high[half*32+k] |= (q >> 4) << 2*part
        raw += low+high+struct.pack("<16b", *scales)+packed
    return bytes(raw)


def load_adapter(path):
    """Read the trained arrays without NumPy."""
    result = {}
    with zipfile.ZipFile(path) as archive:
        for name in ("A", "B", "vocab"):
            raw = archive.read(name+".npy")
            if raw[:8] != b"\x93NUMPY\x01\x00": raise ValueError("The adapter file has an unknown format.")
            start = 10+struct.unpack_from("<H", raw, 8)[0]; head = ast.literal_eval(raw[10:start].decode())
            if head["fortran_order"] or head["descr"] not in ("<f4", "<i8"): raise ValueError("The adapter file has an unknown format.")
            values = array("f" if head["descr"] == "<f4" else "q"); values.frombytes(raw[start:])
            if sys.byteorder == "big": values.byteswap()
            width = head["shape"][1] if len(head["shape"]) == 2 else None
            result[name] = [values[i:i+width] for i in range(0, len(values), width)] if width else list(values)
    return result


def find_output(file):
    """Return (byte offset, row length, rows) of the output layer in a GGUF file."""
    def number(kind): return struct.unpack("<"+kind, file.read(struct.calcsize(kind)))[0]
    def text(): return file.read(number("Q"))
    def skip(kind):
        if kind == 8: text()
        elif kind == 9:
            inner, count = number("I"), number("Q")
            if inner in SCALARS: file.seek(SCALARS[inner]*count, 1)
            else:
                for _ in range(count): skip(inner)
        elif kind in SCALARS: file.seek(SCALARS[kind], 1)
        else: raise ValueError("The base model file has an unknown format.")
    if file.read(4) != b"GGUF" or number("I") not in (2, 3): raise ValueError("The base model file has an unknown format.")
    tensors, fields, align, found = number("Q"), number("Q"), 32, None
    for _ in range(fields):
        key, kind = text(), number("I")
        if key == b"general.alignment" and kind == 4: align = number("I")
        else: skip(kind)
    for _ in range(tensors):
        name, shape = text(), [number("Q") for _ in range(number("I"))]
        kind, offset = number("I"), number("Q")
        if name == b"output.weight": found = kind, offset, shape
    if not found or found[0] != Q6_K or len(found[2]) != 2 or found[2][0] % BLOCK: raise ValueError("The base model's output layer isn't in the expected format.")
    data = -(-file.tell()//align)*align
    return data+found[1], found[2][0], found[2][1]


def new_rows(base, adapter, say):
    """Work out the changed rows as {byte offset: packed row}, and the largest rounding error."""
    start, width, rows = find_output(base)
    a, b, vocab = adapter["A"], adapter["B"], adapter["vocab"]
    if len(a[0]) != width or len(b) != len(vocab) or len(b[0]) != len(a) or len(set(vocab)) != len(vocab) or not all(0 <= t < rows for t in vocab):
        raise ValueError("The adapter doesn't fit this base model.")
    columns, size, result, worst = list(zip(*a)), width//BLOCK*BYTES, {}, 0.0
    for done, (token, mix) in enumerate(zip(vocab, b), 1):
        base.seek(start+token*size); old = base.read(size)
        if len(old) != size: raise ValueError("The base model file is cut short.")
        wanted = [w+sum(map(mul, mix, column)) for w, column in zip(decode(old), columns)]
        raw = encode(wanted)
        size2 = sum(w*w for w in wanted)
        error = sqrt(sum((x-y)**2 for x, y in zip(decode(raw), wanted))/size2) if size2 else 0.0
        if not error <= LARGEST_ERROR: raise ValueError(f"Token {token} lost too much precision ({error:.1%}). Nothing was written.")
        worst = max(worst, error); result[start+token*size] = raw
        if done % 20 == 0 or done == len(vocab): say(f"\rChanged {done} of {len(vocab)} rows ")
    return result, worst


def package(base, folder, adapter=ADAPTER, sha=SHA, size=SIZE, say=None):
    say = say or (lambda text: print(text, end="", flush=True))
    base, folder = Path(base).expanduser(), Path(folder).expanduser()
    if not base.is_file(): raise ValueError(f"There's no file at {base}. Run: python -m training_lab get-teacher")
    target, part = folder/NAME, folder/(NAME+".part")
    if target.exists(): raise ValueError(f"{target} already exists. Move it away first.")
    folder.mkdir(parents=True, exist_ok=True)
    if base.stat().st_size != size: raise ValueError("That isn't the base model ATHENA was trained on.")
    if shutil.disk_usage(folder).free < size+CHUNK: raise ValueError(f"Not enough free disk space. This needs {size/1e9:.1f} GB.")
    try:
        say("Copying and checking the base model...\n")
        check = hashlib.sha256()
        with open(base, "rb") as source, open(part, "wb") as out:
            while block := source.read(CHUNK): check.update(block); out.write(block)
        if check.hexdigest() != sha: raise ValueError("That isn't the base model ATHENA was trained on.")
        with open(base, "rb") as source: rows, worst = new_rows(source, load_adapter(adapter), say)
        with open(part, "r+b") as out:
            for offset, raw in rows.items(): out.seek(offset); out.write(raw)
        say("\nChecking the finished file...\n")
        with open(part, "rb") as file: digest = hashlib.file_digest(file, "sha256").hexdigest()
        os.replace(part, target)
    except BaseException:
        part.unlink(missing_ok=True); raise
    shutil.copyfile(adapter, folder/"athena-adapter.npz")
    (folder/"README.md").write_text(card(digest, len(rows)), encoding="utf8")
    return target, len(rows), worst


def card(digest, rows):
    return f"""---
license: apache-2.0
base_model: Qwen/Qwen2.5-Coder-7B-Instruct-GGUF
language: en
tags: [gguf, code, teacher]
---
# ATHENA teacher 7B

A language model fine-tuned to choose what a small coding model should practice next. It is part of
[ATHENA](https://github.com/nguyen038619-source/Athena-AI).

`{NAME}` is one file that runs in llama.cpp and programs built on it. SHA-256: `{digest}`

## What was changed

This is a modified version of [Qwen2.5-Coder-7B-Instruct Q4_K_M]({URL}) by the Qwen team, shared under the
[Apache 2.0 license](https://www.apache.org/licenses/LICENSE-2.0). ATHENA trained a rank-32 adapter of 120,000 values for its output layer.
Here that adapter is merged into {rows} rows of the layer, one per trained token. Everything else is the original model.
`athena-adapter.npz` holds the trained values on their own.

## Results and limits

- Asked for a named skill, or for something it can't teach, it chose correctly in 16 of 16 development requests.
- Asked to choose from test scores alone, it was right in 2 of 8. ATHENA adds a separate score-reading rule for that, which reached 8 of 8.
  That rule is code in the ATHENA repository and is **not** inside this file.
- These are small development sets, looked at while building it. They don't show that its lessons beat plain training.
- It was trained on ATHENA's planning prompt and knows four skills: gradients, prediction errors, classification and statistics.
  General chat was not tested after training.
- ATHENA itself downloads the original base and adds the adapter while running, so it doesn't load this file yet.
"""


def compare(base, merged):
    """Load the real models one after the other and ask both for the same plans."""
    sys.path.insert(0, str(HERE.parent/"CodeJudge/src"))
    import tempfile
    from llama_cpp import Llama
    from .harness.policy import SKILLS
    from .harness.session import decide, teacher
    counts = {name: [i % 3, 4] for i, name in enumerate(SKILLS)}
    goals = ["Teach gradient clipping", "Learn accuracy", "Compute variance", "Balance the curriculum", "Write a fantasy story"]
    def ask(model):
        try: return [decide(model, goal, counts) for goal in goals]
        finally: model.close()
    with tempfile.TemporaryDirectory() as folder: wanted = ask(teacher(str(base), Path(folder), True))
    got = ask(Llama(model_path=str(merged), n_ctx=1024, n_threads=10, n_threads_batch=12, verbose=False))
    for goal, one, two in zip(goals, wanted, got): print(f"{'same     ' if one == two else 'DIFFERENT'} {goal}: {json.dumps(two)}")
    return wanted == got


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m teacher_model.package", description="Join the base model and ATHENA's adapter into one file.")
    parser.add_argument("base", nargs="?", default=str(HERE.parent/BASE_NAME), help="The 7B base model file")
    parser.add_argument("--to", default=str(HERE.parent/"athena-teacher"), help="Folder for the finished files")
    parser.add_argument("--try", dest="test", action="store_true", help="Then load both versions and check that they choose the same plans")
    args = parser.parse_args(argv)
    try:
        path, rows, worst = package(args.base, args.to)
        print(f"Ready: {path}\n{rows} rows changed, with at most {worst:.2%} rounding error.")
        if args.test and not compare(args.base, path):
            print("The two versions chose different plans, so don't share this file yet.", file=sys.stderr)
            return 1
    except (ValueError, OSError) as error:
        print(f"\n{error}", file=sys.stderr)
        return 1
    except ImportError as error:
        print(f"\nThe file is made, but it couldn't be tried: {error.name} isn't installed. Step 3 of readmeinstaller.md shows how.", file=sys.stderr)
        return 1
    if not args.test: print("Not tried yet. Run it with --try before you share it.")
    print(f'\nTo share it, sign in to Hugging Face, then run:\n  hf upload YOUR-NAME/athena-teacher-7b "{path.parent}" .')
    return 0


if __name__ == "__main__": raise SystemExit(main())
