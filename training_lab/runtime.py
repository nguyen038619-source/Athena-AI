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
from .formatting import DECODING, FORMAT, MAX_NEW_TOKENS
from .storage import atomic
from .model_artifacts import validate_adapter


def training_controls(hp):
    from .contracts import bounded
    controls = {"micro_batch_size": hp.get("micro_batch_size", 1), "gradient_accumulation_steps": hp.get("gradient_accumulation_steps", 1),
                "save_every": hp.get("save_every", 1), "eval_every": hp.get("eval_every", 1)}
    bounded(controls["micro_batch_size"], 1, 4, True); bounded(controls["gradient_accumulation_steps"], 1, 16, True)
    for key in ("save_every", "eval_every"): bounded(controls[key], 1, hp["steps"], True)
    return controls


def runtime_error_code(error):
    if isinstance(error, MemoryError): return "HOST_OUT_OF_MEMORY"
    if "out of memory" in str(error).lower() or "outofmemory" in type(error).__name__.lower(): return "TRAINING_OUT_OF_MEMORY"
    return "WORKER_FAILED_"+type(error).__name__.upper()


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
        total = sum(exp)
        return [x/total for x in exp]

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

    def optimizer_step(self, rows, lr):
        pairs = [pair for row in rows for pair in self.pairs(row)]
        if not pairs: raise ValueError("NO_ANSWER_TOKENS")
        da = [[0.0 for _ in range(self.rank)] for _ in self.a]
        db = [[0.0 for _ in self.alphabet] for _ in range(self.rank)]
        loss = 0.0
        for previous, target in pairs:
            p = self.probabilities(previous); loss -= math.log(max(p[target], 1e-30))
            delta = [value-(index == target) for index, value in enumerate(p)]
            for rank in range(self.rank):
                da[previous][rank] += sum(delta[j]*self.b[rank][j] for j in range(len(p)))
                for j in range(len(p)): db[rank][j] += self.a[previous][rank]*delta[j]
        for i in range(len(self.a)):
            for rank in range(self.rank): self.a[i][rank] -= lr*da[i][rank]/len(pairs)
        for rank in range(self.rank):
            for j in range(len(self.alphabet)): self.b[rank][j] -= lr*db[rank][j]/len(pairs)
        return loss/len(pairs), len(pairs)

    def save(self, path):
        atomic(Path(path)/"adapter.json", {"alphabet": self.alphabet, "a": self.a, "b": self.b})

    def generate(self, prompt, max_new_tokens=128):
        previous, out = self.vocab.get("\n", 0), []
        for _ in range(max_new_tokens):
            chances = self.probabilities(previous)
            previous = max(range(len(chances)), key=chances.__getitem__)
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
    if hp["device"] == "cuda" and not torch.cuda.is_available(): raise ValueError("CUDA_UNAVAILABLE")
    dtype = torch.float32 if hp["device"] == "cpu" else torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    if hp["device"] == "cuda":
        torch.cuda.set_per_process_memory_fraction(min(1.0, memory_bytes/torch.cuda.get_device_properties(0).total_memory))
    model = AutoModelForCausalLM.from_pretrained(base, local_files_only=True, trust_remote_code=False,
                                               use_safetensors=True, torch_dtype=dtype,
                                               device_map={"": hp["device"]})  # Straight to the GPU: no second copy in RAM.
    if adapter: model = PeftModel.from_pretrained(model, adapter, is_trainable=training, local_files_only=True)
    elif training:
        # Keep adapters in fp32 for stable unscaled AdamW updates on fp16 bases.
        model = get_peft_model(model, LoraConfig(r=hp["rank"], lora_alpha=hp["rank"]*2,
                         target_modules=hp["target_modules"], lora_dropout=0.0, bias="none", task_type="CAUSAL_LM"))
    if training:
        for parameter in model.parameters():
            if parameter.requires_grad: parameter.data = parameter.data.float()
        if hp["device"] == "cuda":
            # Recompute activations instead of storing them, so an 8 GB card keeps headroom.
            model.enable_input_require_grads(); model.config.use_cache = False
            model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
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
    controls = training_controls(hp)
    records = read(job["dataset"])["records"]
    train_rows = [r for r in records if r["split"] == "train"]
    val_rows = [r for r in records if r["split"] == "validation"]
    if not train_rows or not val_rows: raise ValueError("TRAIN_VALIDATION_REQUIRED")
    out = Path(job["adapter"])
    parent = starting_adapter(job, training=True)
    if parent and (out.parent.resolve().is_relative_to(Path(parent).resolve()) or Path(parent).resolve().is_relative_to(out.parent.resolve())):
        raise ValueError("CANDIDATE_OVERWRITES_PARENT")
    if out.parent.resolve().is_relative_to(Path(job["base"]).resolve()) or Path(job["base"]).resolve().is_relative_to(out.parent.resolve()):
        raise ValueError("CANDIDATE_OVERWRITES_BASE")
    if fingerprint(job["base"]) != job["base_fingerprint"]: raise ValueError("BASE_CHANGED")
    started = time.monotonic(); tokens = 0
    previous = None
    examples_per_step = controls["micro_batch_size"]*controls["gradient_accumulation_steps"]
    def step_rows(step):
        start = (step-1)*examples_per_step
        return [train_rows[(start+i)%len(train_rows)] for i in range(examples_per_step)]
    def save_step(step, save):
        nonlocal previous
        step_dir = out.parent/"checkpoints"/("step_%06d" % step)
        save(step_dir)
        atomic(out.parent/"last_good.json", {"step": step, "adapter": str(step_dir), "complete_training": False})
        if previous is not None: shutil.rmtree(previous)
        previous = step_dir
    if cfg["mode"] == "fixture":
        student = FixtureStudent(job["base"], hp["rank"], cfg["seed"], parent)
        if any(len(formatted(row)) > hp["sequence_length"] for row in records): raise ValueError("FIXTURE_SEQUENCE_TOO_LONG")
        before = digest([student.a, student.b])
        trainable_count = sum(map(len, student.a))+sum(map(len, student.b)); total_count = trainable_count
        emit("student_loaded", {"trainable_parameters": trainable_count,
                                "total_parameters": total_count,
                                "tokenizer": "fixture-character-v1", "device": "cpu"})
        for step in range(1, hp["steps"]+1):
            if not boundary(): return None
            rows = step_rows(step)
            count = sum(len(student.pairs(row)) for row in rows)
            if tokens+count > cfg["budget"]["max_tokens"]: raise ValueError("TOKEN_BUDGET_EXCEEDED")
            tick = time.monotonic()
            loss, count = student.optimizer_step(rows, hp["learning_rate"]); tokens += count
            validation = sum(student.loss(r)[0] for r in val_rows)/len(val_rows) if step % controls["eval_every"] == 0 or step == hp["steps"] else None
            if step % controls["save_every"] == 0 or step == hp["steps"]: save_step(step, student.save)
            emit("optimizer_step", {"step": step, "tokens": tokens, "training_loss": loss, "validation_loss": validation,
                                    "step_seconds": time.monotonic()-tick, "gpu_memory_bytes": None})
        changed = before != digest([student.a, student.b])
    else:
        import torch
        model, tokenizer = peft_model(job["base"], hp, cfg["seed"], cfg["budget"]["max_memory_bytes"], adapter=parent, training=True)
        parameters = [p for p in model.parameters() if p.requires_grad]
        if not parameters: raise ValueError("NO_TRAINABLE_PARAMETERS")
        before = [p.detach().cpu().clone() for p in parameters]
        trainable_count = sum(p.numel() for p in parameters); total_count = sum(p.numel() for p in model.parameters())
        emit("student_loaded", {"trainable_parameters": trainable_count,
                                "total_parameters": total_count,
                                "tokenizer": str(tokenizer.name_or_path), "device": hp["device"]})
        from .formatting import answer_ids, prompt_ids
        if tokenizer.eos_token_id is None: raise ValueError("TOKENIZER_END_TOKEN_REQUIRED")
        role = job.get("role", "student")
        optimizer = torch.optim.AdamW(parameters, lr=hp["learning_rate"])
        def encode(row):
            # Encode prefix and answer separately so masking cannot depend on a BPE boundary.
            prefix = prompt_ids(tokenizer, row["prompt"], role)
            answer = answer_ids(tokenizer, row["answer"])
            ids = prefix+answer
            # A cut-off answer would silently become a wrong training target.
            if not answer or len(ids) > hp["sequence_length"]: raise ValueError("ANSWER_TRUNCATED")
            return ids, [-100]*len(prefix)+ids[len(prefix):]
        def batch(rows):
            encoded = [encode(row) for row in rows]; width = max(len(ids) for ids, _ in encoded)
            return {"input_ids": torch.tensor([ids+[tokenizer.pad_token_id]*(width-len(ids)) for ids, _ in encoded], device=hp["device"]),
                    "attention_mask": torch.tensor([[1]*len(ids)+[0]*(width-len(ids)) for ids, _ in encoded], device=hp["device"]),
                    "labels": torch.tensor([labels+[-100]*(width-len(labels)) for _, labels in encoded], device=hp["device"])}
        # Validate every record before performing any optimizer update.
        for row in records: encode(row)
        for step in range(1, hp["steps"]+1):
            if not boundary(): return None
            rows = step_rows(step)
            count = sum(len(encode(row)[0]) for row in rows)
            if tokens+count > cfg["budget"]["max_tokens"]: raise ValueError("TOKEN_BUDGET_EXCEEDED")
            tick = time.monotonic(); model.train(); optimizer.zero_grad(set_to_none=True)
            losses = []
            for accumulation in range(controls["gradient_accumulation_steps"]):
                offset = accumulation*controls["micro_batch_size"]
                incoming = batch(rows[offset:offset+controls["micro_batch_size"]])
                loss = model(**incoming).loss
                if not torch.isfinite(loss): raise ValueError("NONFINITE_TRAINING_LOSS")
                losses.append(float(loss.item())); (loss/controls["gradient_accumulation_steps"]).backward()
            torch.nn.utils.clip_grad_norm_(parameters, 1.0); optimizer.step()
            tokens += count; model.eval()
            validation = None
            if step % controls["eval_every"] == 0 or step == hp["steps"]:
                with torch.no_grad(): validation = sum(float(model(**batch([r])).loss.item()) for r in val_rows)/len(val_rows)
            if step % controls["save_every"] == 0 or step == hp["steps"]:
                save_step(step, lambda p: model.save_pretrained(p, safe_serialization=True))
            emit("optimizer_step", {"step": step, "tokens": tokens, "training_loss": sum(losses)/len(losses), "validation_loss": validation,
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
                "adapter_fingerprint": fingerprint(out), "text_format": "fixture-newline" if cfg["mode"] == "fixture" else FORMAT,
                "decoding": {**DECODING, "max_new_tokens": 128 if cfg["mode"] == "fixture" else MAX_NEW_TOKENS}}
    manifest["training_controls"] = controls
    manifest["token_definition"] = "answer_characters" if cfg["mode"] == "fixture" else "nonpadding_prompt_and_answer_tokens"
    manifest.update(trainable_parameters=trainable_count, total_parameters=total_count, reload_verified=False,
                    parameter_representation="stored_rank_factors_with_conceptual_zero_base" if cfg["mode"] == "fixture" else "loaded_model_tensors")
    if cfg["mode"] == "fixture": manifest["conceptual_zero_base_elements"] = len(student.alphabet)**2
    if parent:
        manifest.update(starting_adapter_fingerprint=job["starting_adapter_fingerprint"],
                        lineage=list(job.get("lineage", [cfg["model_id"]])))
    atomic(out.parent/"checkpoint_manifest.json", manifest)
    return manifest


def generator(job):
    cfg = job["config"]; hp = cfg["hyperparameters"]
    adapter = job.get("load_adapter") or starting_adapter(job)
    if cfg["mode"] == "fixture":
        generate_fixture = FixtureStudent(job["base"], hp["rank"], cfg["seed"], adapter).generate
        def fixture_generate(prompt, max_new_tokens=128):
            output = generate_fixture(prompt, max_new_tokens)
            if callable(job.get("generation_callback")): job["generation_callback"]({"input_tokens": 1, "generated_tokens": len(output), "fixture": True})
            return output
        student = generate_fixture.__self__
        def fixture_hidden(prompt, code):
            rows = [student.a[student.vocab[c]] for c in prompt+"\n"+code if c in student.vocab]
            return [sum(column)/len(rows) for column in zip(*rows)] if rows else [0.0]*student.rank
        fixture_generate.hidden = fixture_hidden
        return fixture_generate
    import torch
    from .formatting import answer_ids, prompt_ids
    model, tokenizer = peft_model(job["base"], hp, cfg["seed"], cfg["budget"]["max_memory_bytes"], adapter=adapter)
    model.eval()
    def generate(prompt, max_new_tokens=MAX_NEW_TOKENS):
        ids = torch.tensor([prompt_ids(tokenizer, prompt, job.get("role", "student"))], device=hp["device"])
        inputs = {"input_ids": ids, "attention_mask": torch.ones_like(ids)}
        if inputs["input_ids"].shape[1] > job.get("prompt_limit", hp["sequence_length"]): raise ValueError("PROMPT_EXCEEDS_SEQUENCE_LENGTH")
        with torch.no_grad():
            output = model.generate(**inputs, **DECODING, max_new_tokens=max_new_tokens, pad_token_id=tokenizer.pad_token_id)
        if callable(job.get("generation_callback")):
            job["generation_callback"]({"input_tokens": int(inputs["input_ids"].shape[1]), "generated_tokens": int(output.shape[1]-inputs["input_ids"].shape[1]), "fixture": False})
        return tokenizer.decode(output[0, inputs["input_ids"].shape[1]:], skip_special_tokens=True)
    def hidden(prompt, code):
        """Mean last-layer state over the code: what the student itself represents about its draft."""
        prefix = prompt_ids(tokenizer, prompt, job.get("role", "student")); answer = answer_ids(tokenizer, code) or [tokenizer.pad_token_id]
        ids = torch.tensor([(prefix+answer)[:2048]], device=hp["device"])
        with torch.no_grad(): states = model(input_ids=ids, output_hidden_states=True, use_cache=False).hidden_states[-1][0]
        return states[min(len(prefix), len(states)-1):].float().mean(0).cpu().tolist()
    generate.hidden = hidden
    return generate
