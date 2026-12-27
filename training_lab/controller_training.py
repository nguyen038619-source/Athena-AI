"""Separate controller preparation and explicitly approved later execution.

No preparation call imports torch, runs optimization, downloads a model or
promotes a controller. The parent supervisor owns the global GPU scheduling slot.
"""
import argparse
from datetime import datetime, timezone
import importlib.metadata
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid
from .contracts import VERSION, beneath, bounded, config, digest, fields, fingerprint, identifier, loads, read, skill_identifier
from .controller_evaluation import compare_controller, model_prompt, score_predictions, validate_suite
from .limits import directory_bytes
from .model_artifacts import inspect_model
from .storage import atomic


def _now(): return datetime.now(timezone.utc).isoformat()


def controller_config(body, model_id, backend):
    fields(body, (), ("budget", "hyperparameters", "seed", "objective", "mode"))
    raw = dict(body); raw_hp = dict(raw.pop("hyperparameters", {}))
    optional = {"micro_batch_size": 1, "gradient_accumulation_steps": 1, "save_every": 1, "eval_every": 1}
    controls = {key: raw_hp.pop(key, default) for key, default in optional.items()}
    normalized = config(dict(raw, model_id=model_id, dataset="controller-export.json", evaluation="controller-diagnostics.json",
                             mode=raw.get("mode", backend), hyperparameters=raw_hp))
    if normalized["mode"] != backend: raise ValueError("CONTROLLER_BACKEND_MISMATCH")
    for key in ("micro_batch_size", "gradient_accumulation_steps"):
        bounded(controls[key], 1, 4 if key == "micro_batch_size" else 16, True)
    for key in ("save_every", "eval_every"): bounded(controls[key], 1, normalized["hyperparameters"]["steps"], True)
    normalized["hyperparameters"].update(controls)
    return normalized


def validate_controller_export(data):
    fields(data, ("schema_version", "role", "records"))
    if data["schema_version"] != VERSION or data["role"] != "controller": raise ValueError("CONTROLLER_DATASET_REQUIRED")
    if not isinstance(data["records"], list) or not 2 <= len(data["records"]) <= 4096: raise ValueError("INVALID_CONTROLLER_DATASET_SIZE")
    ids = set(); families = {}; codes = set(); counts = {"train": 0, "validation": 0}
    for row in data["records"]:
        fields(row, ("id", "family", "split", "prompt", "answer", "license", "source_revision", "verified", "training_eligible", "skill_ids"))
        identifier(row["id"]); identifier(row["family"])
        if row["id"] in ids: raise ValueError("DUPLICATE_CONTROLLER_RECORD")
        ids.add(row["id"])
        if row["split"] not in counts: raise ValueError("PROTECTED_CONTROLLER_DATA_REFUSED")
        if row["verified"] is not True or row["training_eligible"] is not True or row["license"] not in {"owned", "MIT", "Apache-2.0", "BSD-3-Clause", "CC0-1.0"}:
            raise ValueError("CONTROLLER_DATA_NOT_ELIGIBLE")
        if not isinstance(row["source_revision"], str) or not row["source_revision"]: raise ValueError("PROVENANCE_REQUIRED")
        if not isinstance(row["skill_ids"], list) or not row["skill_ids"]: raise ValueError("SKILL_IDS_REQUIRED")
        for skill in row["skill_ids"]: skill_identifier(skill)
        for key in ("prompt", "answer"):
            if not isinstance(row[key], str) or not 1 <= len(row[key]) <= 16000: raise ValueError("INVALID_CONTROLLER_TEXT")
            if re.search(r"(?i)(BEGIN .*PRIVATE KEY|ak_athena_|\bsk-[A-Za-z0-9_-]{16,}|\bgh[pousr]_[A-Za-z0-9_]{20,}|(?:api_key|password|access_token)\s*[:=]\s*['\"]?\w{8})", row[key]):
                raise ValueError("POSSIBLE_SECRET_REFUSED")
        answer = loads(row["answer"])
        from .data_science import is_plan_prompt, parse_plan_prompt, validate_practice
        if is_plan_prompt(row["prompt"]): validate_practice(parse_plan_prompt(row["prompt"]), answer)
        else:
            fields(answer, ("decision", "action", "evidence_ids", "budget", "hyperparameters", "rationale", "expected_outcome"))
            if answer["decision"] not in {"approve", "reject", "request_evidence"}: raise ValueError("INVALID_CONTROLLER_TARGET")
        family = row["family"]; normalized = "".join(row["answer"].split())
        if family in families and families[family] != row["split"] or normalized in codes: raise ValueError("CONTROLLER_DATA_LEAKAGE")
        families[family] = row["split"]; codes.add(normalized); counts[row["split"]] += 1
    if not all(counts.values()): raise ValueError("CONTROLLER_TRAIN_VALIDATION_REQUIRED")
    return {"hash": digest(data), "counts": counts, "families": sorted(families), "positive_records": len(ids)}


class ControllerTrainingService:
    def __init__(self, store, model_root, data_root, controller_state_root, *, evaluation_root):
        self.store = store; self.model_root = Path(model_root).resolve(); self.data_root = Path(data_root).resolve()
        self.evaluation_root = Path(evaluation_root).resolve(); self.root = Path(controller_state_root).absolute()
        if any(p.is_symlink() for p in (self.root, *self.root.parents)): raise ValueError("SYMLINK_REFUSED")
        for source in (self.model_root, self.data_root, self.evaluation_root):
            if self.root.resolve().is_relative_to(source) or source.is_relative_to(self.root.resolve()): raise ValueError("CONTROLLER_ROOTS_MUST_BE_SEPARATE")
        if self.evaluation_root == self.data_root or self.evaluation_root.is_relative_to(self.data_root):
            raise ValueError("PROTECTED_DIAGNOSTICS_ROOT_REQUIRED")
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700); self.lock = threading.RLock(); self.active = None; self.deadline = None

    def _path(self, study_id, filename):
        identifier(study_id); return beneath(self.root, study_id+"/"+filename)

    def status(self, study_id): return read(self._path(study_id, "status.json"))
    inspect = status

    def events(self, study_id, after=0):
        self.status(study_id); bounded(after, 0, 2**53, True)
        path = self._path(study_id, "training/events.jsonl"); rows = []
        if path.exists():
            if path.stat().st_size > 2*1024*1024: raise ValueError("CONTROLLER_TELEMETRY_BUDGET_EXCEEDED")
            for line in path.read_text().splitlines(keepends=True):
                if not line.endswith("\n"): continue
                event = loads(line)
                if event["sequence"] > after: rows.append(event)
                if len(rows) >= 200: break
        return {"events": rows, "cursor": rows[-1]["sequence"] if rows else after}

    def _update(self, study_id, **changes):
        with self.lock:
            status = self.status(study_id)
            if status["state"] == "CANCELLED" and changes.get("state", "CANCELLED") != "CANCELLED": raise ValueError("CONTROLLER_CANCELLED")
            status.update(changes, updated_at=_now())
            atomic(self._path(study_id, "status.json"), status)
            return status

    def prepare(self, body):
        fields(body, ("controller_id", "dataset", "diagnostics", "config"))
        model = self.store.model(identifier(body["controller_id"]))
        if model.get("role") not in {"teacher", "controller"}: raise ValueError("CONTROLLER_MODEL_REQUIRED")
        if model.get("kind", "base") != "base": raise ValueError("CONTROLLER_BASE_REQUIRED")
        base = beneath(self.model_root, model["path"])
        metadata = inspect_model(base, expected_fingerprint=model["fingerprint"])
        cfg = controller_config(body["config"], model["model_id"], model["backend"])
        data_path = beneath(self.data_root, body["dataset"]); data = read(data_path); qa = validate_controller_export(data)
        diagnostic_path = beneath(self.evaluation_root, body["diagnostics"]); suite = validate_suite(read(diagnostic_path))
        if set(qa["families"]) & {t["family"] for t in suite["tasks"]+suite.get("planning", [])}: raise ValueError("CONTROLLER_DIAGNOSTIC_LEAKAGE")
        if (len(suite["tasks"])+len(suite.get("planning", [])))*2 > cfg["budget"]["max_samples"]: raise ValueError("CONTROLLER_DIAGNOSTIC_SAMPLE_BUDGET")
        versions = {}
        for name in ("torch", "transformers", "peft", "safetensors"):
            try: versions[name] = importlib.metadata.version(name)
            except importlib.metadata.PackageNotFoundError: versions[name] = None
        fixture = model["backend"] == "fixture"
        readiness = {"no_training_performed": True, "dependencies": versions,
                     "dependencies_available": fixture or all(versions.values()), "cuda": "not_probed",
                     "tokenizer_compatibility": "fixture_character_checked" if fixture else "requires_owner_tokenizer_smoke",
                     "production_run_verified": False, "budget_scope": "per_explicit_training_or_evaluation_operation"}
        if fixture:
            alphabet = read(base/"fixture.json")["alphabet"]
            if any(c not in alphabet for r in data["records"] for c in r["prompt"]+"\n"+r["answer"]): raise ValueError("FIXTURE_UNKNOWN_TOKEN")
            if any(len(r["prompt"]+"\n"+r["answer"]) > cfg["hyperparameters"]["sequence_length"] for r in data["records"]): raise ValueError("FIXTURE_SEQUENCE_TOO_LONG")
        study_id = "controller_"+uuid.uuid4().hex
        prepared = {"schema_version": VERSION, "study_id": study_id, "role": "controller", "created_at": _now(),
                    "model": model, "model_metadata": metadata, "base": str(base), "base_fingerprint": model["fingerprint"],
                    "dataset_source": str(data_path), "dataset_hash": qa["hash"], "dataset_qa": qa,
                    "diagnostics_source": str(diagnostic_path), "diagnostics_hash": digest(suite),
                    "diagnostic_task_count": len(suite["tasks"]), "config": cfg, "fixture": fixture, "preflight": readiness}
        prepared_hash = digest(prepared)
        with self.lock:
            folder = self.root/study_id; folder.mkdir()
            atomic(self._path(study_id, "preparation.json"), prepared)
            atomic(self._path(study_id, "data/controller-export.json"), data)
            atomic(self._path(study_id, "control.json"), {"action": "run"})
            atomic(self._path(study_id, "status.json"), {"schema_version": VERSION, "study_id": study_id, "role": "controller",
                   "state": "PREPARED", "preparation_hash": prepared_hash, "fixture": fixture, "preflight": readiness,
                   "config": cfg, "base_fingerprint": model["fingerprint"], "model_metadata": metadata,
                   "dataset": {"hash": qa["hash"], "counts": qa["counts"]},
                   "diagnostics": {"hash": digest(suite), "task_count": len(suite["tasks"])},
                   "base_model_id": model["model_id"], "approval": None, "checkpoint": None, "evaluation": None, "error": None})
        return self.status(study_id)

    def _pinned(self, study_id):
        prepared = read(self._path(study_id, "preparation.json")); status = self.status(study_id)
        if digest(prepared) != status["preparation_hash"]: raise ValueError("CONTROLLER_PREPARATION_CHANGED")
        if fingerprint(prepared["base"]) != prepared["base_fingerprint"]: raise ValueError("CONTROLLER_BASE_CHANGED")
        for source, expected in ((prepared["dataset_source"], prepared["dataset_hash"]), (str(self._path(study_id, "data/controller-export.json")), prepared["dataset_hash"]),
                                 (prepared["diagnostics_source"], prepared["diagnostics_hash"])):
            if digest(read(source)) != expected: raise ValueError("CONTROLLER_INPUT_CHANGED")
        if status["checkpoint"] and fingerprint(self._path(study_id, "candidate/adapter")) != status["checkpoint"]["adapter_fingerprint"]:
            raise ValueError("CONTROLLER_CANDIDATE_CHANGED")
        return prepared, status

    def approve(self, study_id, body):
        fields(body, ("preparation_hash",))
        with self.lock:
            prepared, status = self._pinned(study_id)
            if status["state"] != "PREPARED": raise ValueError("ILLEGAL_CONTROLLER_STATE")
            if body["preparation_hash"] != status["preparation_hash"]: raise ValueError("STALE_CONTROLLER_APPROVAL")
            approval = {"preparation_hash": status["preparation_hash"], "approved_at": _now(), "role": "controller"}
            atomic(self._path(study_id, "approval.json"), approval)
            return self._update(study_id, state="APPROVED", approval=approval)

    def promote(self, study_id, body):
        """Owner decision: make an evaluated adapter selectable as a new controller version."""
        fields(body, ("adapter_fingerprint",))
        with self.lock:
            prepared, status = self._pinned(study_id)
            if status["state"] != "COMPLETE" or not status["evaluation"]: raise ValueError("EVALUATED_CONTROLLER_REQUIRED")
            checkpoint = status["checkpoint"]
            if body["adapter_fingerprint"] != checkpoint["adapter_fingerprint"]: raise ValueError("STALE_CONTROLLER_PROMOTION")
            if checkpoint.get("reload_verified") is not True or checkpoint.get("parameters_changed") is not True: raise ValueError("CONTROLLER_CHECKPOINT_UNVERIFIED")
            if status["evaluation"]["delta"] < 0: raise ValueError("CONTROLLER_REGRESSION_NOT_PROMOTABLE")
            planning = status["evaluation"].get("planning")
            if planning and planning["candidate_valid"] < planning["baseline_valid"]: raise ValueError("CONTROLLER_PLANNING_REGRESSION")
            base = prepared["model"]
            record = dict(base, model_id="promoted_"+study_id, kind="controller_candidate", role="teacher", base_id=base["model_id"],
                          adapter=str(self._path(study_id, "candidate/adapter")), checkpoint=checkpoint, promoted_at=_now(),
                          diagnostic_delta=status["evaluation"]["delta"], generalization_established=False)
            self.store.register(record)
            return self._update(study_id, promoted_model_id=record["model_id"])

    def cancel(self, study_id):
        with self.lock:
            status = self.status(study_id)
            if status["state"] in {"CANCELLED", "COMPLETE", "FAILED", "BUDGET_EXCEEDED"}: raise ValueError("ILLEGAL_CONTROLLER_STATE")
            atomic(self._path(study_id, "control.json"), {"action": "cancel"})
            return self._update(study_id, state="CANCELLED")

    def _worker(self, study_id, operation, *, adapter=None):
        prepared, status = self._pinned(study_id)
        job = {"study_id": study_id, "operation": operation, "preparation": str(self._path(study_id, "preparation.json")),
               "preparation_hash": status["preparation_hash"], "approval": str(self._path(study_id, "approval.json")),
               "control": str(self._path(study_id, "control.json")), "dataset": str(self._path(study_id, "data/controller-export.json")),
               "adapter": str(self._path(study_id, "candidate/adapter")), "load_adapter": adapter,
               "progress": str(self._path(study_id, "training/events.jsonl")),
               "result": str(self._path(study_id, "jobs/"+operation+".result.json"))}
        job_path = self._path(study_id, "jobs/"+operation+".json"); atomic(job_path, job)
        repo = Path(__file__).resolve().parents[1]
        env = {key: os.environ[key] for key in ("PATH", "HOME", "SYSTEMROOT", "WINDIR", "TMPDIR", "TEMP", "TMP") if key in os.environ}
        env.update(PYTHONPATH=str(repo), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false", OMP_NUM_THREADS="2")
        process = subprocess.Popen([sys.executable, "-m", "training_lab.controller_training", "--worker", str(job_path)],
                                   cwd=repo, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        started = time.monotonic(); budget = prepared["config"]["budget"]; sampled = 0.0
        try:
            while process.poll() is None:
                if self.status(study_id)["state"] == "CANCELLED": raise ValueError("CONTROLLER_CANCELLED")
                if time.monotonic()-started > budget["max_seconds"] or self.deadline is not None and time.monotonic() > self.deadline:
                    raise ValueError("CONTROLLER_RUNTIME_BUDGET_EXCEEDED")
                if time.monotonic()-sampled > .25:
                    from .limits import resident_bytes
                    sampled = time.monotonic(); memory = resident_bytes(process.pid)
                    if memory is not None and memory > budget["max_memory_bytes"]: raise ValueError("CONTROLLER_MEMORY_BUDGET_EXCEEDED")
                if directory_bytes(self.root/study_id) > budget["max_disk_bytes"]:
                    raise ValueError("CONTROLLER_DISK_BUDGET_EXCEEDED")
                time.sleep(.03)
            result = read(job["result"])
            if self.status(study_id)["state"] == "CANCELLED": raise ValueError("CONTROLLER_CANCELLED")
            if process.returncode or not result.get("ok"): raise ValueError(result.get("error", "CONTROLLER_WORKER_FAILED"))
            return result["result"]
        finally:
            if process.poll() is None:
                process.terminate()
                try: process.wait(timeout=5)
                except subprocess.TimeoutExpired: process.kill(); process.wait(timeout=5)

    def start(self, study_id, body, *, execute=False):
        fields(body, ("preparation_hash",))
        if execute is not True: raise ValueError("EXPLICIT_CONTROLLER_START_REQUIRED")
        with self.lock:
            prepared, status = self._pinned(study_id)
            if status["state"] != "APPROVED" or not status["approval"]: raise ValueError("CONTROLLER_APPROVAL_REQUIRED")
            if body["preparation_hash"] != status["preparation_hash"] or status["approval"]["preparation_hash"] != status["preparation_hash"]:
                raise ValueError("STALE_CONTROLLER_APPROVAL")
            if not prepared["preflight"]["dependencies_available"]: raise ValueError("CONTROLLER_DEPENDENCIES_UNAVAILABLE")
            if self.active: raise ValueError("CONTROLLER_JOB_ALREADY_ACTIVE")
            self.active = study_id; self.deadline = time.monotonic()+prepared["config"]["budget"]["max_seconds"]
            self._update(study_id, state="TRAINING")
        try:
            checkpoint = self._worker(study_id, "train")
            if checkpoint is None: raise ValueError("CONTROLLER_CANCELLED")
            self._update(study_id, state="CHECKPOINT_VALIDATION", checkpoint=checkpoint)
            if self._worker(study_id, "reload", adapter=str(self._path(study_id, "candidate/adapter"))).get("reload_verified") is not True:
                raise ValueError("CONTROLLER_RELOAD_FAILED")
            checkpoint["reload_verified"] = True
            atomic(self._path(study_id, "candidate/checkpoint_manifest.json"), checkpoint)
            return self._update(study_id, state="TRAINED_PENDING_EVALUATION", checkpoint=checkpoint)
        except Exception as error:
            if self.status(study_id)["state"] == "CANCELLED": return self.status(study_id)
            code = str(error) if isinstance(error, ValueError) and str(error).isupper() else classify_runtime_error(error)
            last_path = self._path(study_id, "candidate/last_good.json")
            return self._update(study_id, state="BUDGET_EXCEEDED" if "BUDGET" in code else "FAILED", error=code,
                                last_good=read(last_path) if last_path.exists() else None)
        finally:
            with self.lock: self.active = None; self.deadline = None

    def evaluate(self, study_id, base_predictions=None, candidate_predictions=None):
        with self.lock:
            prepared, status = self._pinned(study_id)
            if status["state"] != "TRAINED_PENDING_EVALUATION": raise ValueError("TRAINED_CONTROLLER_REQUIRED")
            if (base_predictions is None) != (candidate_predictions is None): raise ValueError("PAIRED_CONTROLLER_PREDICTIONS_REQUIRED")
            if self.active: raise ValueError("CONTROLLER_JOB_ALREADY_ACTIVE")
            self.active = study_id; self.deadline = time.monotonic()+prepared["config"]["budget"]["max_seconds"]
            self._update(study_id, state="EVALUATING")
        try:
            suite = read(prepared["diagnostics_source"])
            if base_predictions is None:
                baseline = self._worker(study_id, "diagnostics-base")
                candidate = self._worker(study_id, "diagnostics-candidate", adapter=str(self._path(study_id, "candidate/adapter")))
            else:
                baseline = score_predictions(suite, base_predictions, model_id=prepared["model"]["model_id"], checkpoint_id=prepared["base_fingerprint"])
                candidate = score_predictions(suite, candidate_predictions, model_id=prepared["model"]["model_id"], checkpoint_id=status["checkpoint"]["adapter_fingerprint"])
            comparison = compare_controller(baseline, candidate)
            atomic(self._path(study_id, "evaluation/comparison.json"), comparison)
            return self._update(study_id, state="COMPLETE", evaluation=comparison)
        except Exception as error:
            if self.status(study_id)["state"] == "CANCELLED": return self.status(study_id)
            code = str(error) if isinstance(error, ValueError) and str(error).isupper() else classify_runtime_error(error)
            return self._update(study_id, state="BUDGET_EXCEEDED" if "BUDGET" in code else "FAILED", error=code)
        finally:
            with self.lock: self.active = None; self.deadline = None


def classify_runtime_error(error):
    if isinstance(error, MemoryError): return "CONTROLLER_HOST_OUT_OF_MEMORY"
    if "out of memory" in str(error).lower() or "outofmemory" in type(error).__name__.lower(): return "CONTROLLER_OUT_OF_MEMORY"
    return "CONTROLLER_WORKER_"+type(error).__name__.upper()


def _execute_worker(job_path):
    job = read(job_path); prepared = read(job["preparation"])
    if digest(prepared) != job["preparation_hash"] or read(job["approval"])["preparation_hash"] != job["preparation_hash"]:
        raise ValueError("STALE_CONTROLLER_APPROVAL")
    if prepared["role"] != "controller" or prepared["model"].get("role") not in {"teacher", "controller"}: raise ValueError("CONTROLLER_MODEL_REQUIRED")
    if fingerprint(prepared["base"]) != prepared["base_fingerprint"] or digest(read(job["dataset"])) != prepared["dataset_hash"]:
        raise ValueError("CONTROLLER_INPUT_CHANGED")
    from .formatting import unfence
    from .runtime import generator, train
    runtime_job = {"config": prepared["config"], "base": prepared["base"], "base_fingerprint": prepared["base_fingerprint"],
                   "dataset": job["dataset"], "dataset_hash": prepared["dataset_hash"], "adapter": job["adapter"], "role": "controller"}
    def boundary(): return read(job["control"])["action"] != "cancel"
    sequence = 0
    def emit(kind, payload):
        nonlocal sequence
        sequence += 1
        path = Path(job["progress"]); path.parent.mkdir(parents=True, exist_ok=True)
        from .contracts import canonical
        with path.open("a") as stream: stream.write(canonical({"schema_version": VERSION, "sequence": sequence, "timestamp": _now(), "source": "trusted_controller_worker", "type": kind, "payload": payload, "role": "controller", "fixture": prepared["fixture"]})+"\n")
    if job["operation"] == "train":
        result = train(runtime_job, emit, boundary)
        if result is not None:
            result["role"] = "controller"; atomic(Path(job["adapter"]).parent/"checkpoint_manifest.json", result)
        return result
    if job["load_adapter"]: runtime_job["load_adapter"] = job["load_adapter"]
    if job["operation"] == "reload": return {"reload_verified": isinstance(generator(runtime_job)("controller", 2), str)}
    suite = validate_suite(read(prepared["diagnostics_source"]))
    if digest(suite) != prepared["diagnostics_hash"]: raise ValueError("CONTROLLER_INPUT_CHANGED")
    if job["operation"] not in {"diagnostics-base", "diagnostics-candidate"}: raise ValueError("INVALID_CONTROLLER_OPERATION")
    usage = {"input_tokens": 0, "generated_tokens": 0}
    def observed(item):
        for key in usage: usage[key] += item[key]
    runtime_job["generation_callback"] = observed
    from .data_science import plan_prompt, score_plans
    generate = generator(runtime_job); predictions = {}; plans = {}; remaining = prepared["config"]["budget"]["max_tokens"]//2
    for task in suite["tasks"]+suite.get("planning", []):
        if not boundary(): raise ValueError("CONTROLLER_CANCELLED")
        input_reserve = 1 if prepared["fixture"] else prepared["config"]["hyperparameters"]["sequence_length"]
        cap = min(64 if prepared["fixture"] else 512, remaining-input_reserve)
        if cap < 1: raise ValueError("CONTROLLER_DIAGNOSTIC_TOKEN_BUDGET_EXCEEDED")
        before = sum(usage.values())
        if "allowed" in task: plans[task["id"]] = generate(plan_prompt(task["allowed"], task["evidence"]), max_new_tokens=cap)
        else: predictions[task["id"]] = unfence(generate(model_prompt(task), max_new_tokens=cap))
        remaining -= sum(usage.values())-before
    result = score_predictions(suite, predictions, model_id=prepared["model"]["model_id"],
                             checkpoint_id=fingerprint(job["load_adapter"]) if job["load_adapter"] else prepared["base_fingerprint"],
                             source="local_model_generation")
    result["generation_usage"] = usage
    if suite.get("planning"): result["planning"] = score_plans(suite["planning"], plans)
    return result


def main():
    parser = argparse.ArgumentParser(); parser.add_argument("--worker", required=True); args = parser.parse_args()
    job = read(args.worker)
    try: atomic(job["result"], {"ok": True, "result": _execute_worker(args.worker)}); return 0
    except Exception as error:
        code = str(error) if isinstance(error, ValueError) and str(error).isupper() else classify_runtime_error(error)
        atomic(job["result"], {"ok": False, "error": code})
        if "torch" in sys.modules:
            try: sys.modules["torch"].cuda.empty_cache()
            except Exception: pass
        return 1


if __name__ == "__main__": raise SystemExit(main())
