"""Strict operator contracts. No model, data or executable downloads."""
import hashlib
import json
import math
from pathlib import Path
import re

VERSION = "1.0.0"
PHASES = ("CREATED", "PREFLIGHT", "BASELINE_EVALUATION", "PROPOSAL", "AWAITING_APPROVAL",
          "DATA_PREPARATION", "TRAINING", "CHECKPOINT_VALIDATION", "VALIDATION_EVALUATION", "COMPARISON", "COMPLETE")
TERMINAL = {"COMPLETE", "CANCELLED", "FAILED", "BUDGET_EXCEEDED"}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def loads(value):
    def pairs(items):
        result = {}
        for k, v in items:
            if k in result: raise ValueError("DUPLICATE_JSON_KEY")
            result[k] = v
        return result
    def invalid(_): raise ValueError("NONFINITE_JSON")
    return json.loads(value, object_pairs_hook=pairs, parse_constant=invalid)


def read(path, limit=8*1024*1024):
    path = Path(path)
    if any(p.name == ".env" or p.name.startswith(".env.") for p in (path, path.resolve())):
        raise ValueError("SECRET_FILE_REFUSED")
    with path.open("rb") as stream: raw = stream.read(limit+1)
    if len(raw) > limit: raise ValueError("INPUT_TOO_LARGE")
    return loads(raw)


def fields(data, required, optional=()):
    if not isinstance(data, dict) or set(data)-set(required)-set(optional) or set(required)-set(data):
        raise ValueError("INVALID_CONTRACT_FIELDS")


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", value):
        raise ValueError("INVALID_IDENTIFIER")
    return value


def skill_identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value):
        raise ValueError("INVALID_SKILL_IDENTIFIER")
    return value


def bounded(value, low, high, integer=False):
    if type(value) not in ({int} if integer else {int, float}) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError("INVALID_NUMERIC_BOUND")
    return value


def beneath(root, relative):
    root = Path(root).resolve()
    if not isinstance(relative, str) or Path(relative).is_absolute() or ".." in Path(relative).parts:
        raise ValueError("PATH_OUTSIDE_ROOT")
    path = root / relative
    if any(p.is_symlink() for p in (path, *path.parents) if p != root.parent):
        raise ValueError("SYMLINK_REFUSED")
    if not path.resolve().is_relative_to(root): raise ValueError("PATH_OUTSIDE_ROOT")
    return path


def fingerprint(path):
    """Hash authorized model files without following links or reading unrelated secrets."""
    path = Path(path)
    result = []
    for p in sorted(path.rglob("*")):
        if p.is_symlink(): raise ValueError("SYMLINK_REFUSED")
        if not p.is_file(): continue
        if p.name == ".env" or p.name.startswith(".env."): raise ValueError("SECRET_FILE_REFUSED")
        h = hashlib.sha256()
        with p.open("rb") as stream:
            for block in iter(lambda: stream.read(1024*1024), b""): h.update(block)
        result.append([p.relative_to(path).as_posix(), p.stat().st_size, h.hexdigest()])
    if not result: raise ValueError("EMPTY_MODEL")
    return digest(result)


def config(data):
    fields(data, ("model_id", "dataset", "evaluation"), ("mode", "budget", "hyperparameters", "seed", "teacher_id", "objective", "research"))
    result = dict(data)
    identifier(data["model_id"])
    result.setdefault("objective", "Evaluate the approved bounded coding-model intervention.")
    if not isinstance(result["objective"], str) or not 1 <= len(result["objective"].strip()) <= 2000:
        raise ValueError("INVALID_OBJECTIVE")
    if "research" in data and (not isinstance(data["research"], str) or not 1 <= len(data["research"]) <= 256):
        raise ValueError("INVALID_RESEARCH_PATH")
    if data.get("teacher_id"):
        identifier(data["teacher_id"])
        if data["teacher_id"] == data["model_id"]: raise ValueError("TEACHER_MUST_BE_SEPARATE")
    for key in ("dataset", "evaluation"):
        if not isinstance(data[key], str) or len(data[key]) > 256: raise ValueError("INVALID_DATA_PATH")
    result.setdefault("mode", "scaffold")
    if result["mode"] not in {"scaffold", "fixture", "local_peft"}: raise ValueError("INVALID_MODE")
    budget = {"max_steps": 8, "max_seconds": 300, "max_samples": 8, "max_disk_bytes": 268435456,
              "max_tokens": 8192, "max_interventions": 1, "max_memory_bytes": 6442450944}
    incoming = data.get("budget", {})
    fields(incoming, (), budget)
    budget.update(incoming)
    for key, high in {"max_steps": 1000, "max_seconds": 3600, "max_samples": 64,
                      "max_disk_bytes": 2147483648, "max_tokens": 1000000,
                      "max_interventions": 1, "max_memory_bytes": 8589934592}.items():
        bounded(budget[key], 1, high, True)
    result["budget"] = budget
    hp = {"steps": min(8, budget["max_steps"]), "learning_rate": 0.001, "rank": 4, "sequence_length": 128,
          "target_modules": ["q_proj", "v_proj"], "device": "cpu", "micro_batch_size": 1,
          "gradient_accumulation_steps": 1, "save_every": 1, "eval_every": 1}
    fields(data.get("hyperparameters", {}), (), hp)
    hp.update(data.get("hyperparameters", {}))
    bounded(hp["steps"], 1, budget["max_steps"], True)
    bounded(hp["learning_rate"], 1e-6, 0.1)
    bounded(hp["rank"], 1, 16, True)
    bounded(hp["sequence_length"], 16, 2048, True)
    bounded(hp["micro_batch_size"], 1, 4, True)
    bounded(hp["gradient_accumulation_steps"], 1, 16, True)
    for name in ("save_every", "eval_every"): bounded(hp[name], 1, hp["steps"], True)
    if hp["device"] not in {"cpu", "cuda"}: raise ValueError("INVALID_DEVICE")
    if not isinstance(hp["target_modules"], list) or not 1 <= len(hp["target_modules"]) <= 8:
        raise ValueError("INVALID_ADAPTER_TARGETS")
    if any(t not in {"q_proj", "k_proj", "v_proj", "o_proj", "c_attn", "c_proj"} for t in hp["target_modules"]):
        raise ValueError("INVALID_ADAPTER_TARGETS")
    result["hyperparameters"] = hp
    result["seed"] = bounded(data.get("seed", 0), 0, 2**32-1, True)
    return result


def validate_plan(plan, manifest, evidence_ids):
    fields(plan, ("schema_version", "plan_id", "base_id", "base_fingerprint", "dataset_hash", "skill_ids",
                  "evidence_ids", "rationale", "hyperparameters", "budget", "evaluation_strategy", "direction"))
    cfg = manifest["config"]
    if plan["schema_version"] != VERSION: raise ValueError("SCHEMA_VERSION_MISMATCH")
    identifier(plan["plan_id"])
    if plan["base_id"] != cfg["model_id"] or plan["base_fingerprint"] != manifest["model"]["fingerprint"]:
        raise ValueError("BASE_MISMATCH")
    if plan["dataset_hash"] != manifest["data"]["hash"]: raise ValueError("DATASET_MISMATCH")
    if plan["budget"] != cfg["budget"]:
        raise ValueError("PLAN_OUTSIDE_OPERATOR_ENVELOPE")
    hp, envelope = plan["hyperparameters"], cfg["hyperparameters"]
    fields(hp, envelope)
    for key in ("steps", "rank"): bounded(hp[key], 1, envelope[key], True)
    if manifest["model"].get("starting_adapter") and hp["rank"] != envelope["rank"]:
        raise ValueError("CONTINUATION_CONFIGURATION_MISMATCH")
    bounded(hp["learning_rate"], 1e-6, envelope["learning_rate"])
    if any(hp[k] != envelope[k] for k in ("sequence_length", "target_modules", "device")):
        raise ValueError("PLAN_OUTSIDE_OPERATOR_ENVELOPE")
    if any(hp.get(k, 1) != envelope.get(k, 1) for k in ("micro_batch_size", "gradient_accumulation_steps", "save_every", "eval_every")):
        raise ValueError("PLAN_OUTSIDE_OPERATOR_ENVELOPE")
    if plan["evaluation_strategy"] != "paired-greedy-v1" or plan["direction"] not in {"manual_fixed_plan", "local_teacher"}:
        raise ValueError("UNSUPPORTED_PLAN")
    if not isinstance(plan["evidence_ids"], list) or not plan["evidence_ids"] or set(plan["evidence_ids"])-set(evidence_ids):
        raise ValueError("MISSING_EVIDENCE")
    if not isinstance(plan["skill_ids"], list) or not plan["skill_ids"]: raise ValueError("SKILLS_REQUIRED")
    for skill in plan["skill_ids"]: skill_identifier(skill)
    if set(plan["skill_ids"])-set(manifest["data"]["skill_ids"]): raise ValueError("UNKNOWN_TARGET_SKILL")
    if not isinstance(plan["rationale"], str) or not 1 <= len(plan["rationale"]) <= 1000: raise ValueError("INVALID_RATIONALE")
    return plan
