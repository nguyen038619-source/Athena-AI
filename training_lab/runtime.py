"""Trusted training/inference implementations. Never executes generated code.

The stdlib rank-factorized character fixture is a real optimizer/reload test,
not a pretrained coding model or a GPU training claim.
"""
import importlib.metadata
import importlib.util
import math
from pathlib import Path
import random
import shutil
import time
from .contracts import read, digest, fingerprint
from .storage import atomic
from .model_artifacts import validate_adapter


def environment():
    packages = {}
    for name in ("torch", "transformers", "peft", "safetensors"):
        try: packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError: packages[name] = None
    result = {"dependencies": packages, "cuda": False, "device": "cpu", "gpu_memory_bytes": None}
    if packages["torch"]:
        import torch
        result["cuda"] = torch.cuda.is_available()
        if result["cuda"]:
            result.update(device=torch.cuda.get_device_name(0), gpu_memory_bytes=torch.cuda.get_device_properties(0).total_memory)
    return result


def formatted(row): return row["prompt"] + "\n" + row["answer"]


class FixtureStudent:
    def __init__(self, base, rank, seed=0, adapter=None):
        spec = read(Path(base)/"fixture.json")
        if spec.get("kind") != "character-low-rank-fixture-v1": raise ValueError("INVALID_FIXTURE_MODEL")
        self.alphabet = spec["alphabet"]
        if not isinstance(self.alphabet, str) or not 2 <= len(self.alphabet) <= 128 or len(set(self.alphabet)) != len(self.alphabet):
            raise ValueError("INVALID_FIXTURE_ALPHABET")
        self.vocab = {c: i for i, c in enumerate(self.alphabet)}
        n = len(self.alphabet)
        rng = random.Random(seed)
        self.a = [[rng.uniform(-0.1, 0.1) for _ in range(rank)] for _ in range(n)]
        self.b = [[0.0 for _ in range(n)] for _ in range(rank)]
        if adapter:
            saved = read(Path(adapter)/"adapter.json")
            if saved["alphabet"] != self.alphabet: raise ValueError("TOKENIZER_MISMATCH")
            validate_adapter(adapter, {"rank": len(saved["b"])}, "fixture", alphabet=self.alphabet)
            self.a, self.b = saved["a"], saved["b"]
        self.rank = len(self.b)

    def pairs(self, row):
        text = formatted(row)
        if any(c not in self.vocab for c in text): raise ValueError("FIXTURE_UNKNOWN_TOKEN")
        start = len(row["prompt"])+1
        return [(self.vocab[text[i-1]], self.vocab[text[i]]) for i in range(start, len(text))]

    def probabilities(self, prev):
        logits = [sum(self.a[prev][k]*self.b[k][j] for k in range(self.rank)) for j in range(len(self.alphabet))]
        maximum = max(logits)
        exp = [math.exp(x-maximum) for x in logits]
        return [x/sum(exp) for x in exp]

    def loss(self, row, lr=None):
        pairs = self.pairs(row)
        total = 0.0
        for prev, target in pairs:
            p = self.probabilities(prev)
            total -= math.log(max(p[target], 1e-30))
            if lr is not None:
                delta = [v-(j == target) for j, v in enumerate(p)]
                old = self.a[prev][:]
                grad = [sum(delta[j]*self.b[k][j] for j in range(len(p))) for k in range(self.rank)]
                for k in range(self.rank):
                    self.a[prev][k] -= lr*grad[k]
                    for j in range(len(p)): self.b[k][j] -= lr*old[k]*delta[j]
        return total/max(1, len(pairs)), len(pairs)

    def save(self, path):
        atomic(Path(path)/"adapter.json", {"alphabet": self.alphabet, "a": self.a, "b": self.b})

    def generate(self, prompt, max_new_tokens=128):
        previous, out = self.vocab.get("\n", 0), []
        for _ in range(max_new_tokens):
            previous = max(range(len(self.alphabet)), key=lambda j: self.probabilities(previous)[j])
            out.append(self.alphabet[previous])
        return "".join(out)


def peft_model(base, hp, seed, memory_bytes, adapter=None, training=False):
    if adapter:
        if training: validate_adapter(adapter, hp, "local_peft")
        elif not (Path(adapter)/"adapter_model.safetensors").is_file(): raise ValueError("SAFE_ADAPTER_REQUIRED")
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from peft import LoraConfig, get_peft_model, PeftModel
    torch.manual_seed(seed)
    tokenizer = AutoTokenizer.from_pretrained(base, local_files_only=True, trust_remote_code=False)
    if tokenizer.pad_token_id is None: tokenizer.pad_token = tokenizer.eos_token
    dtype = torch.float32 if hp["device"] == "cpu" else torch.float16
    if hp["device"] == "cuda":
        if not torch.cuda.is_available(): raise ValueError("CUDA_UNAVAILABLE")
        torch.cuda.set_per_process_memory_fraction(min(1.0, memory_bytes/torch.cuda.get_device_properties(0).total_memory))
    model = AutoModelForCausalLM.from_pretrained(base, local_files_only=True, trust_remote_code=False,
                                               use_safetensors=True, torch_dtype=dtype).to(hp["device"])
    if adapter: model = PeftModel.from_pretrained(model, adapter, is_trainable=training, local_files_only=True)
    elif training:
        # Keep adapters in fp32 for stable unscaled AdamW updates on fp16 bases.
        model = get_peft_model(model, LoraConfig(r=hp["rank"], lora_alpha=hp["rank"]*2,
                         target_modules=hp["target_modules"], lora_dropout=0.0, bias="none", task_type="CAUSAL_LM"))
    if training:
        for parameter in model.parameters():
            if parameter.requires_grad: parameter.data = parameter.data.float()
    return model, tokenizer


def starting_adapter(job, *, training=False):
    adapter = job.get("starting_adapter")
    if not adapter: return None
    expected = job.get("starting_adapter_fingerprint")
    if not isinstance(expected, str) or not expected: raise ValueError("STARTING_ADAPTER_FINGERPRINT_REQUIRED")
    if fingerprint(adapter) != expected: raise ValueError("STARTING_ADAPTER_CHANGED")
    if training:
        cfg = job["config"]
        alphabet = read(Path(job["base"])/"fixture.json").get("alphabet") if cfg["mode"] == "fixture" else None
        validate_adapter(adapter, cfg["hyperparameters"], "fixture" if cfg["mode"] == "fixture" else "local_peft", alphabet=alphabet)
    return adapter


def train(job, emit, boundary):
    cfg = job["config"]; hp = cfg["hyperparameters"]
    records = read(job["dataset"])["records"]
    train_rows = [r for r in records if r["split"] == "train"]
    val_rows = [r for r in records if r["split"] == "validation"]
    out = Path(job["adapter"])
    parent = starting_adapter(job, training=True)
    if parent and (out.parent.resolve().is_relative_to(Path(parent).resolve()) or Path(parent).resolve().is_relative_to(out.parent.resolve())):
        raise ValueError("CANDIDATE_OVERWRITES_PARENT")
    if out.parent.resolve().is_relative_to(Path(job["base"]).resolve()) or Path(job["base"]).resolve().is_relative_to(out.parent.resolve()):
        raise ValueError("CANDIDATE_OVERWRITES_BASE")
    if fingerprint(job["base"]) != job["base_fingerprint"]: raise ValueError("BASE_CHANGED")
    started = time.monotonic(); tokens = 0
    previous = None
    def save_step(step, save):
        nonlocal previous
        step_dir = out.parent/"checkpoints"/("step_%06d" % step)
        save(step_dir)
        atomic(out.parent/"last_good.json", {"step": step, "adapter": str(step_dir), "complete_training": False})
        if previous is not None: shutil.rmtree(previous)
        previous = step_dir
    if cfg["mode"] == "fixture":
        student = FixtureStudent(job["base"], hp["rank"], cfg["seed"], parent)
        before = digest([student.a, student.b])
        emit("student_loaded", {"trainable_parameters": sum(map(len, student.a))+sum(map(len, student.b)),
                                "total_parameters": len(student.alphabet)**2+sum(map(len, student.a))+sum(map(len, student.b)),
                                "tokenizer": "fixture-character-v1", "device": "cpu"})
        for step in range(1, hp["steps"]+1):
            if not boundary(): return None
            row = train_rows[(step-1)%len(train_rows)]
            count = len(student.pairs(row))
            if tokens+count > cfg["budget"]["max_tokens"]: raise ValueError("TOKEN_BUDGET_EXCEEDED")
            tick = time.monotonic()
            loss, count = student.loss(row, hp["learning_rate"]); tokens += count
            validation = sum(student.loss(r)[0] for r in val_rows)/len(val_rows)
            save_step(step, student.save)
            emit("optimizer_step", {"step": step, "tokens": tokens, "training_loss": loss, "validation_loss": validation,
                                    "step_seconds": time.monotonic()-tick, "gpu_memory_bytes": None})
        changed = before != digest([student.a, student.b])
    else:
        import torch
        model, tokenizer = peft_model(job["base"], hp, cfg["seed"], cfg["budget"]["max_memory_bytes"], adapter=parent, training=True)
        parameters = [p for p in model.parameters() if p.requires_grad]
        if not parameters: raise ValueError("NO_TRAINABLE_PARAMETERS")
        before = [p.detach().cpu().clone() for p in parameters]
        emit("student_loaded", {"trainable_parameters": sum(p.numel() for p in parameters),
                                "total_parameters": sum(p.numel() for p in model.parameters()),
                                "tokenizer": str(tokenizer.name_or_path), "device": hp["device"]})
        optimizer = torch.optim.AdamW(parameters, lr=hp["learning_rate"])
        def batch(row):
            # Encode prefix and answer separately so masking cannot depend on a BPE boundary.
            prefix = tokenizer(row["prompt"]+"\n", add_special_tokens=True)["input_ids"]
            answer = tokenizer(row["answer"], add_special_tokens=False)["input_ids"]
            ids = (prefix+answer)[:hp["sequence_length"]]
            if len(prefix) >= len(ids): raise ValueError("ANSWER_TRUNCATED")
            x = torch.tensor([ids], device=hp["device"])
            labels = x.clone(); labels[:, :len(prefix)] = -100
            return {"input_ids": x, "attention_mask": torch.ones_like(x), "labels": labels}
        # Validate every record before performing any optimizer update.
        for row in records: batch(row)
        for step in range(1, hp["steps"]+1):
            if not boundary(): return None
            incoming = batch(train_rows[(step-1)%len(train_rows)])
            count = int(incoming["attention_mask"].sum().item())
            if tokens+count > cfg["budget"]["max_tokens"]: raise ValueError("TOKEN_BUDGET_EXCEEDED")
            tick = time.monotonic(); model.train(); optimizer.zero_grad(set_to_none=True)
            loss = model(**incoming).loss
            if not torch.isfinite(loss): raise ValueError("NONFINITE_TRAINING_LOSS")
            loss.backward(); torch.nn.utils.clip_grad_norm_(parameters, 1.0); optimizer.step()
            tokens += count; model.eval()
            with torch.no_grad(): validation = sum(float(model(**batch(r)).loss.item()) for r in val_rows)/len(val_rows)
            save_step(step, lambda p: model.save_pretrained(p, safe_serialization=True))
            emit("optimizer_step", {"step": step, "tokens": tokens, "training_loss": float(loss.item()), "validation_loss": validation,
                                    "step_seconds": time.monotonic()-tick,
                                    "gpu_memory_bytes": torch.cuda.max_memory_allocated() if hp["device"] == "cuda" else None})
        changed = any(not torch.equal(a, b.detach().cpu()) for a, b in zip(before, parameters))
    if not boundary(): return None
    if not changed: raise ValueError("PARAMETERS_UNCHANGED")
    if fingerprint(job["base"]) != job["base_fingerprint"]: raise ValueError("BASE_CHANGED")
    starting_adapter(job, training=True)
    # The final alias is copied only after a complete safe checkpoint exists.
    # Cancellation during this copy leaves last_good.json and its adapter intact.
    shutil.copytree(previous, out)
    manifest = {"schema_version": "1.0.0", "base_id": cfg["model_id"], "base_fingerprint": job["base_fingerprint"],
                "dataset_hash": job["dataset_hash"], "parameters_changed": changed, "steps": hp["steps"], "tokens": tokens,
                "elapsed_seconds": time.monotonic()-started, "seed": cfg["seed"], "fixture": cfg["mode"] == "fixture",
                "dependencies": environment()["dependencies"], "hyperparameters": hp,
                "adapter_fingerprint": fingerprint(out), "decoding": {"do_sample": False, "max_new_tokens": 128}}
    if parent:
        manifest.update(starting_adapter_fingerprint=job["starting_adapter_fingerprint"],
                        lineage=list(job.get("lineage", [cfg["model_id"]])))
    atomic(out.parent/"checkpoint_manifest.json", manifest)
    return manifest


def generator(job):
    cfg = job["config"]; hp = cfg["hyperparameters"]
    adapter = job.get("load_adapter") or starting_adapter(job)
    if cfg["mode"] == "fixture":
        return FixtureStudent(job["base"], hp["rank"], cfg["seed"], adapter).generate
    import torch
    model, tokenizer = peft_model(job["base"], hp, cfg["seed"], cfg["budget"]["max_memory_bytes"], adapter=adapter)
    model.eval()
    def generate(prompt, max_new_tokens=128):
        inputs = tokenizer(prompt+"\n", return_tensors="pt", truncation=True, max_length=hp["sequence_length"]).to(hp["device"])
        with torch.no_grad():
            output = model.generate(**inputs, do_sample=False, max_new_tokens=max_new_tokens, pad_token_id=tokenizer.pad_token_id)
        return tokenizer.decode(output[0, inputs["input_ids"].shape[1]:], skip_special_tokens=True)
    return generate
