"""Authorized local metadata and immutable promoted-student lineage resolution.

No model imports, tensor loading, remote access or architecture speculation.
"""
import math
from pathlib import Path
from .contracts import VERSION, beneath, fingerprint, identifier, read


def inspect_model(path, *, expected_fingerprint=None):
    path = Path(path)
    if not path.is_dir(): raise ValueError("MODEL_DIRECTORY_REQUIRED")
    if any(p.is_symlink() for p in (path, *path.parents)): raise ValueError("SYMLINK_REFUSED")
    actual = fingerprint(path)
    if expected_fingerprint is not None and actual != expected_fingerprint: raise ValueError("BASE_CHANGED")
    fixture = (path/"fixture.json").is_file()
    spec = read(path/("fixture.json" if fixture else "config.json"))
    tokenizer = read(path/"tokenizer_config.json") if (path/"tokenizer_config.json").is_file() else {}
    architecture = {"kind": "character-low-rank-fixture-v1"} if fixture else {
        k: spec.get(k) for k in ("model_type", "architectures", "num_hidden_layers", "hidden_size", "vocab_size", "torch_dtype")}
    return {"schema_version": VERSION, "backend": "fixture" if fixture else "local_peft", "fingerprint": actual,
            "architecture": architecture, "tokenizer": {"class": "fixture-character-v1" if fixture else tokenizer.get("tokenizer_class"),
            "revision": tokenizer.get("_commit_hash"), "files_present": sorted(p.name for p in path.iterdir() if p.is_file() and p.name.startswith("tokenizer"))},
            "model_revision": spec.get("_commit_hash"), "total_parameters": None, "trainable_parameters": None,
            "parameter_count_status": "not_loaded", "supported_adapter_modules": None,
            "adapter_module_status": "requires_runtime_inspection", "causal_diagnosis": "not_inferred"}


def validate_adapter(path, hp, backend, *, alphabet=None):
    """Reject incompatible continuation before any ML dependency/model load."""
    path = Path(path)
    if not path.is_dir(): raise ValueError("ADAPTER_DIRECTORY_REQUIRED")
    if any(p.is_symlink() for p in (path, *path.parents)): raise ValueError("SYMLINK_REFUSED")
    if backend == "fixture":
        data = read(path/"adapter.json")
        if set(data) != {"alphabet", "a", "b"}: raise ValueError("INVALID_FIXTURE_ADAPTER")
        chars, a, b = data["alphabet"], data["a"], data["b"]
        if not isinstance(chars, str) or not 2 <= len(chars) <= 128 or len(set(chars)) != len(chars): raise ValueError("INVALID_FIXTURE_ADAPTER")
        if alphabet is not None and alphabet != chars: raise ValueError("TOKENIZER_MISMATCH")
        rank = hp["rank"]
        if type(rank) is not int or not 1 <= rank <= 16: raise ValueError("ADAPTER_RANK_MISMATCH")
        if not isinstance(a, list) or not isinstance(b, list) or len(a) != len(chars) or len(b) != rank:
            raise ValueError("ADAPTER_RANK_MISMATCH")
        for rows, width in ((a, rank), (b, len(chars))):
            for row in rows:
                if not isinstance(row, list) or len(row) != width: raise ValueError("ADAPTER_RANK_MISMATCH")
                if any(type(x) not in {int, float} or not math.isfinite(x) for x in row): raise ValueError("INVALID_FIXTURE_ADAPTER")
        return {"rank": rank, "target_modules": [], "format": "fixture-json"}
    if backend != "local_peft": raise ValueError("UNSUPPORTED_MODEL_BACKEND")
    cfg = read(path/"adapter_config.json")
    if cfg.get("peft_type") != "LORA" or cfg.get("task_type") != "CAUSAL_LM": raise ValueError("UNSUPPORTED_ADAPTER_TYPE")
    if type(cfg.get("r")) is not int or cfg["r"] != hp["rank"]: raise ValueError("ADAPTER_RANK_MISMATCH")
    targets = cfg.get("target_modules")
    if not isinstance(targets, list) or not targets or any(not isinstance(t, str) for t in targets): raise ValueError("UNSUPPORTED_ADAPTER_TARGETS")
    if set(targets) != set(hp["target_modules"]): raise ValueError("ADAPTER_TARGET_MISMATCH")
    if cfg.get("rank_pattern") or cfg.get("alpha_pattern") or cfg.get("modules_to_save"):
        raise ValueError("UNSUPPORTED_ADAPTER_CONFIGURATION")
    if not (path/"adapter_model.safetensors").is_file(): raise ValueError("SAFE_ADAPTER_REQUIRED")
    return {"rank": cfg["r"], "target_modules": sorted(targets), "format": "peft-safetensors"}


def _authorized_adapter(value, state_root):
    if not isinstance(value, str) or ".." in Path(value).parts: raise ValueError("PATH_OUTSIDE_ROOT")
    root, path = Path(state_root).resolve(), Path(value)
    if path.is_absolute():
        try: relative = path.relative_to(root).as_posix()
        except ValueError as error: raise ValueError("PATH_OUTSIDE_ROOT") from error
    else: relative = value
    path = beneath(root, relative)
    if not path.is_dir(): raise ValueError("ADAPTER_DIRECTORY_REQUIRED")
    return path


def resolve_student(store, model_id, model_root, *, state_root=None):
    """Resolve a registered base/promoted student, verifying every parent artifact."""
    identifier(model_id)
    state_root = state_root or store.root
    seen = set()
    def resolve(current):
        if current in seen or len(seen) >= 32: raise ValueError("CYCLIC_MODEL_LINEAGE")
        seen.add(current)
        record = store.model(current)
        if record.get("role") != "student": raise ValueError("STUDENT_MODEL_REQUIRED")
        candidate = record.get("kind") == "candidate" or "checkpoint" in record
        if not candidate:
            if record.get("kind", "base") != "base": raise ValueError("UNSUPPORTED_MODEL_KIND")
            base = beneath(model_root, record.get("path"))
            if not base.is_dir(): raise ValueError("MODEL_DIRECTORY_REQUIRED")
            actual = fingerprint(base)
            if actual != record.get("fingerprint"): raise ValueError("BASE_CHANGED")
            if record.get("backend") not in {"fixture", "local_peft"}: raise ValueError("UNSUPPORTED_MODEL_BACKEND")
            return {"model_id": current, "role": "student", "backend": record["backend"], "base_model_id": current,
                    "base_path": str(base), "base_fingerprint": actual, "starting_adapter": None,
                    "starting_adapter_fingerprint": None, "lineage": [current], "hyperparameters": None,
                    "base_record": record, "model_record": record}
        if not record.get("promoted_at"): raise ValueError("EXPLICIT_PROMOTION_REQUIRED")
        parent_id = identifier(record.get("base_id"))
        parent = resolve(parent_id)
        checkpoint = record.get("checkpoint")
        if not isinstance(checkpoint, dict) or checkpoint.get("schema_version") != VERSION: raise ValueError("INVALID_CHECKPOINT_MANIFEST")
        if checkpoint.get("base_id") != parent_id or checkpoint.get("base_fingerprint") != parent["base_fingerprint"]:
            raise ValueError("CHECKPOINT_BASE_MISMATCH")
        if checkpoint.get("parameters_changed") is not True: raise ValueError("PARAMETERS_UNCHANGED")
        if checkpoint.get("fixture") is not (parent["backend"] == "fixture"): raise ValueError("BACKEND_MODE_MISMATCH")
        if parent["starting_adapter_fingerprint"] != checkpoint.get("starting_adapter_fingerprint"):
            raise ValueError("CHECKPOINT_PARENT_MISMATCH")
        adapter = _authorized_adapter(record.get("adapter"), state_root)
        actual = fingerprint(adapter)
        if actual != checkpoint.get("adapter_fingerprint"): raise ValueError("CANDIDATE_CHANGED")
        hp = checkpoint.get("hyperparameters")
        if not isinstance(hp, dict) or type(hp.get("rank")) is not int: raise ValueError("INVALID_ADAPTER_CONFIGURATION")
        alphabet = read(Path(parent["base_path"])/"fixture.json").get("alphabet") if parent["backend"] == "fixture" else None
        validate_adapter(adapter, hp, parent["backend"], alphabet=alphabet)
        return dict(parent, model_id=current, starting_adapter=str(adapter), starting_adapter_fingerprint=actual,
                    lineage=parent["lineage"]+[current], hyperparameters=hp, model_record=record)
    return resolve(model_id)


def resolve_controller(store, record_or_id, model_root):
    """Worker inputs for a controller base or an owner-promoted adapter, re-verified on every use."""
    record = store.model(record_or_id) if isinstance(record_or_id, str) else record_or_id
    if record.get("role") != "teacher": raise ValueError("CONTROLLER_MODEL_REQUIRED")
    base = beneath(model_root, record["path"])
    if fingerprint(base) != record["fingerprint"]: raise ValueError("TEACHER_CHANGED")
    job = {"teacher_base": str(base)}
    if record.get("kind", "base") == "base": return job
    if record["kind"] != "controller_candidate" or not record.get("promoted_at"): raise ValueError("EXPLICIT_PROMOTION_REQUIRED")
    checkpoint = record["checkpoint"]
    if checkpoint.get("role") != "controller" or checkpoint.get("base_fingerprint") != record["fingerprint"]: raise ValueError("CHECKPOINT_BASE_MISMATCH")
    adapter = _authorized_adapter(record["adapter"], store.root)
    if fingerprint(adapter) != checkpoint["adapter_fingerprint"]: raise ValueError("CONTROLLER_CANDIDATE_CHANGED")
    return dict(job, teacher_adapter=str(adapter), teacher_adapter_fingerprint=checkpoint["adapter_fingerprint"])
