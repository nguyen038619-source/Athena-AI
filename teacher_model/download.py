"""Download the 7B teacher model: resumable, checked, and standard library only. The student is never downloaded."""
import hashlib
from http.client import HTTPException
import os
from pathlib import Path
import shutil
import sys
import time
import urllib.error
import urllib.request

NAME = "qwen2.5-coder-7b-instruct-q4_k_m.gguf"
SIZE = 4683073536
SHA = "509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c"
URL = ("https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/13fb94bfda8c8cf22497dc57b78f391a9acb426a/"+NAME)
ROOT = Path(__file__).resolve().parents[1]
CHUNK = 1 << 20


def matches(path, size, sha):
    if path.stat().st_size != size: return False
    with open(path, "rb") as file: return hashlib.file_digest(file, "sha256").hexdigest() == sha


def fetch(url, part, size, say):
    """Add the missing bytes to the partial file. A dropped connection raises, and the next call carries on."""
    start = part.stat().st_size if part.exists() else 0
    request = urllib.request.Request(url, headers={"User-Agent": "python-urllib", **({"Range": f"bytes={start}-"} if start else {})})
    with urllib.request.urlopen(request, timeout=60) as reply:
        if start and reply.status != 206: start = 0  # This server can't resume, so begin again.
        shown = 0
        with open(part, "ab" if start else "wb") as file:
            while block := reply.read(CHUNK):
                start += len(block)
                if start > size: raise ValueError("The server sent a different file than expected.")
                file.write(block)
                if time.monotonic()-shown > 1 or start == size:
                    shown = time.monotonic()
                    say(f"\r{start/1e9:.2f} of {size/1e9:.2f} GB ({100*start//size}%) ")


def download(folder=ROOT, url=URL, size=SIZE, sha=SHA, tries=5, pause=3, say=None):
    say = say or (lambda text: print(text, end="", flush=True))
    folder = Path(folder).expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    target, part = folder/NAME, folder/(NAME+".part")
    if target.exists():
        say("Checking the file that is already here...\n")
        if matches(target, size, sha): return target
        raise ValueError(f"{target} is not the expected teacher file. Move it away, then run this again.")
    if part.exists() and part.stat().st_size > size: part.unlink()
    have = part.stat().st_size if part.exists() else 0
    if shutil.disk_usage(folder).free < size-have+CHUNK: raise ValueError(f"Not enough free disk space. This needs {(size-have)/1e9:.1f} GB more.")
    failed = 0
    while (part.stat().st_size if part.exists() else -1) < size:
        before = part.stat().st_size if part.exists() else 0
        try: fetch(url, part, size, say)
        except (OSError, HTTPException) as error:
            if isinstance(error, urllib.error.HTTPError) and error.code in (401, 403, 404, 410): raise ValueError(f"The server refused the download ({error.code}).") from None
            reason = str(getattr(error, "reason", error))
            if "CERTIFICATE_VERIFY_FAILED" in reason: raise ValueError("Python couldn't verify the secure connection. Use the direct link below instead.") from None
        after = part.stat().st_size if part.exists() else 0
        if after >= size: break
        failed = 0 if after > before else failed+1
        if failed >= tries: raise ValueError("The connection keeps failing. Run the same command again to carry on from here.")
        say("\nConnection lost. Carrying on...\n")
        time.sleep(pause)
    say("\nChecking the file...\n")
    if not matches(part, size, sha):
        part.unlink()
        raise ValueError("The download was damaged, so it was removed. Run the same command again.")
    os.replace(part, target)
    return target


def main(folder=None):
    folder = folder or ROOT
    print("Downloading ATHENA's 7B teacher model (4.7 GB). It picks up where it left off if you stop it.")
    try: path = download(folder)
    except KeyboardInterrupt:
        print("\nPaused. Run the same command again to carry on.")
        return 130
    except (ValueError, OSError) as error:
        print(f"\n{error}\nDirect link: {URL}\nSave the file in {Path(folder).expanduser().resolve()}", file=sys.stderr)
        return 1
    print(f"Ready: {path}")
    if path.parent == ROOT: print("The desktop app connects to it the next time you open it.")
    return 0
