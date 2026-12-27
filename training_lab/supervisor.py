"""Bounded local experiment lifecycle. Only this module advances run state."""
from dataclasses import asdict
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import uuid
from . import integrations
from .contracts import (VERSION, PHASES, TERMINAL, config, fields, identifier, bounded,
                        beneath, fingerprint, digest, read, loads, validate_plan)
from .data import snapshot
from .storage import Store, atomic, now
from .limits import directory_bytes, resident_bytes


class Supervisor:
    def __init__(self, root, model_root, data_root, evaluation_root, *, image=None, knowledge_ledger=None, hardware=None):
        self.store = Store(root)
        self.model_root, self.data_root, self.evaluation_root = [Path(p).resolve() for p in (model_root, data_root, evaluation_root)]
        roots = [self.store.root, self.model_root, self.data_root, self.evaluation_root]
        if any(a.is_relative_to(b) or b.is_relative_to(a) for i, a in enumerate(roots) for b in roots[i+1:]):
            raise ValueError("ARTIFACT_ROOTS_MUST_BE_SEPARATE")
        self.image = image
        self.knowledge = integrations.KnowledgeBridge(knowledge_ledger)
        self.hardware = hardware
        self.gate = threading.RLock()
        self.active = None
        self.threads = {}
        self._feedback = None
        self.external_cancellations = {}
        self.external_cancel_events = {}
        self._pipeline = None
        # A dead process cannot safely resume an optimizer. Retain last-good artifacts.
        for run in self.store.list():
            if run["state"] not in TERMINAL | {"CREATED", "AWAITING_APPROVAL", "PROPOSAL"}:
                self.store.update(run["run_id"], "supervisor_recovered", state="FAILED", error="SUPERVISOR_RESTARTED")

    def register(self, body):
        fields(body, ("model_id", "path", "license", "provenance", "backend"), ("role",))
        identifier(body["model_id"])
        if body.get("role", "student") not in {"student", "teacher", "controller"}: raise ValueError("INVALID_MODEL_ROLE")
        if body["backend"] not in {"fixture", "local_peft"}: raise ValueError("UNSUPPORTED_MODEL_BACKEND")
        if body["license"] not in {"owned", "Apache-2.0", "MIT", "BSD-3-Clause", "CC0-1.0"}: raise ValueError("MODEL_LICENSE_UNRESOLVED")
        if not isinstance(body["provenance"], str) or not 1 <= len(body["provenance"]) <= 512: raise ValueError("MODEL_PROVENANCE_REQUIRED")
        path = beneath(self.model_root, body["path"])
        if not path.is_dir(): raise ValueError("MODEL_DIRECTORY_REQUIRED")
        if body["backend"] == "local_peft" and (not list(path.glob("*.safetensors")) or not (path/"config.json").is_file()):
            raise ValueError("TRAINABLE_SAFETENSORS_MODEL_REQUIRED")
        if body["backend"] == "fixture" and not (path/"fixture.json").is_file(): raise ValueError("FIXTURE_MODEL_REQUIRED")
        record = dict(body, role="teacher" if body.get("role") == "controller" else body.get("role", "student"),
                      kind="base", schema_version=VERSION, fingerprint=fingerprint(path), registered_at=now(), immutable=True)
        return self.store.register(record)

    def capabilities(self):
        controllers = [m["model_id"] for m in self.store.models() if m.get("role") == "teacher"]
        return {"schema_version": VERSION, "status": "available", "active_run": self.active,
                "teacher": "registered" if controllers else "not_available",
                "controller": {"status": "registered" if controllers else "not_available", "model_ids": controllers,
                               "fine_tuning": "prepared_requires_owner_start", "weight_updates_require_separate_approval": True},
                "crawler": "scoped_read_only_requires_owner_scope", "research_branches": "optional_approved_research", "knowledge_feedback": "lab_owned_ledger",
                "knowledge": "configured" if self.knowledge.ledger else "not_available",
                "modes": ["scaffold", "fixture", "local_peft"], "pause": "between_optimizer_steps_only"}

    def pipeline(self):
        if self._pipeline is None:
            from .pipeline import PipelineService
            self._pipeline = PipelineService(self)
        return self._pipeline

    def _feedback_bridge(self):
        if self._feedback is None:
            from .feedback import FeedbackBridge
            self._feedback = FeedbackBridge(self.store.root)
        return self._feedback

    def _evaluation(self, run):
        value = read(beneath(self.evaluation_root, run["manifest"]["config"]["evaluation"]))
        if digest(value) != run["manifest"]["data"]["evaluation_hash"]: raise ValueError("EVALUATION_CHANGED")
        return value

    def _feedback_before(self, run_id, branch, checkpoint_id):
        run = self.store.get(run_id); cfg = run["manifest"]["config"]
        ticket = self._feedback_bridge().precommit(run_id=run_id, branch=branch, model_id=cfg["model_id"],
                    checkpoint_id=checkpoint_id, role="student", tasks=self._evaluation(run)["tasks"],
                    mode="synthetic" if run["fixture"] else "empirical")
        feedback = dict(run.get("feedback", {})); feedback[branch] = {"ticket_id": ticket["ticket_id"], "status": "forecast_committed"}
        self.store.update(run_id, "forecast_committed", {"branch": branch, "ticket_id": ticket["ticket_id"]}, feedback=feedback)

    def _feedback_after(self, run_id, branch, result):
        run = self.store.get(run_id); feedback = dict(run.get("feedback", {}))
        if run["fixture"] and any("report" not in t for t in result.get("tasks", [])):
            context = {"status": "not_available", "reason": "FIXTURE_PROTOCOL_MOCK_HAS_NO_JUDGE_REPORT"}
        else:
            self._feedback_bridge().ingest(feedback[branch]["ticket_id"], result, isolation=result.get("isolation"))
            context = self._feedback_bridge().context(feedback[branch]["ticket_id"])
            context = dict(context, status="available")
        feedback[branch].update(context)
        atomic(self.store.path(run_id, "feedback/"+branch+".json"), feedback[branch])
        self.store.update(run_id, "knowledge_observations_recorded", {"branch": branch, "status": context["status"]},
                          feedback=feedback, artifacts=["feedback/"+branch+".json"])

    def _evidence_ids(self, run):
        ids = ["dataset_snapshot", "baseline_summary"]
        if run.get("feedback", {}).get("baseline", {}).get("status") == "available": ids.append("development_profile")
        if run.get("research"): ids.append("research_selection")
        return ids

    def create(self, body):
        cfg = config(body)
        from .model_artifacts import inspect_model, resolve_student
        resolved = resolve_student(self.store, cfg["model_id"], self.model_root, state_root=self.store.root)
        if resolved["hyperparameters"]:
            hp = dict(resolved["hyperparameters"], steps=cfg["hyperparameters"]["steps"])
            hp.update(body.get("hyperparameters", {}))
            for key in ("rank", "target_modules", "sequence_length"):
                if hp[key] != resolved["hyperparameters"][key]: raise ValueError("CONTINUATION_CONFIGURATION_MISMATCH")
            cfg = config(dict(body, hyperparameters=hp))
        model = dict(resolved["base_record"], model_id=cfg["model_id"], kind=resolved["model_record"].get("kind", "base"),
                     starting_adapter=resolved["starting_adapter"], starting_adapter_fingerprint=resolved["starting_adapter_fingerprint"],
                     lineage=resolved["lineage"], original_base_id=resolved["base_model_id"])
        if cfg["mode"] != "scaffold" and model["backend"] != cfg["mode"]: raise ValueError("BACKEND_MODE_MISMATCH")
        dataset = beneath(self.data_root, cfg["dataset"])
        evaluation = beneath(self.evaluation_root, cfg["evaluation"])
        data, records = snapshot(dataset, evaluation, require_reports=cfg["mode"] == "local_peft")
        teacher = {"status": "not_available", "direction": "manual_fixed_plan"}
        if cfg.get("teacher_id"):
            teacher = self.store.model(cfg["teacher_id"])
            if teacher.get("role") != "teacher" or teacher.get("backend") != "local_peft": raise ValueError("LOCAL_TEACHER_REQUIRED")
            if teacher["path"] == model["path"]: raise ValueError("TEACHER_MUST_BE_SEPARATE")
            teacher = dict(teacher, status="registered", direction="local_teacher")
        if data["evaluation_count"]*2 > cfg["budget"]["max_samples"]: raise ValueError("SAMPLE_BUDGET_EXCEEDED")
        research = None
        if cfg.get("research"):
            from .research_integration import validate_input
            research_input = read(beneath(self.data_root, cfg["research"]))
            validate_input(research_input, cfg)
            research = {"hash": digest(research_input), "acquisition": "approved_local_sources_only"}
        manifest = {"schema_version": VERSION, "run_id": "run_"+uuid.uuid4().hex, "created_at": now(),
                    "config": cfg, "model": model, "data": data, "teacher": teacher,
                    "limitations": ["Finite tasks do not establish generalization.", "No conventional matched control or retention benchmark has run.",
                                    "License and verification declarations require operator review; heuristic secret scanning is incomplete."]}
        if research: manifest["research"] = research
        run = self.store.create(manifest)
        atomic(self.store.path(run["run_id"], "student_metadata.json"),
               inspect_model(resolved["base_path"], expected_fingerprint=resolved["base_fingerprint"]))
        if research: atomic(self.store.path(run["run_id"], "research/input.json"), research_input)
        for split in ("train", "validation"):
            atomic(self.store.path(run["run_id"], "datasets/"+split+"_manifest.json"),
                   {"snapshot_hash": data["hash"], "records": [r for r in records["records"] if r["split"] == split]})
        atomic(self.store.path(run["run_id"], "datasets/snapshot.json"), records)
        return run

    def _job(self, run, operation, **extra):
        from .model_artifacts import resolve_student
        cfg = dict(run["manifest"]["config"])
        if operation == "train" and run["approval"]:
            cfg["hyperparameters"] = run["plan"]["hyperparameters"]
        run_id = run["run_id"]
        folder = self.store.path(run_id, "jobs/"+uuid.uuid4().hex)
        folder.mkdir(parents=True)
        resolved = resolve_student(self.store, cfg["model_id"], self.model_root, state_root=self.store.root)
        if resolved["starting_adapter_fingerprint"] != run["manifest"]["model"].get("starting_adapter_fingerprint"):
            raise ValueError("STARTING_ADAPTER_CHANGED")
        return dict(operation=operation, config=cfg, base=resolved["base_path"],
                    starting_adapter=resolved["starting_adapter"], starting_adapter_fingerprint=resolved["starting_adapter_fingerprint"], lineage=resolved["lineage"],
                    base_fingerprint=run["manifest"]["model"]["fingerprint"], dataset_hash=run["manifest"]["data"]["hash"],
                    evaluation_hash=run["manifest"]["data"]["evaluation_hash"],
                    dataset=str(self.store.path(run_id, "datasets/snapshot.json")),
                    evaluation=str(beneath(self.evaluation_root, cfg["evaluation"])),
                    adapter=str(self.store.path(run_id, "candidate/adapter")), image=self.image,
                    control=str(self.store.path(run_id, "control.json")), result=str(folder/"result.json"),
                    progress=str(folder/"progress.jsonl"), job_path=str(folder/"job.json"), **extra)

    def _worker(self, run_id, operation, **extra):
        run = self.store.get(run_id); job = self._job(run, operation, **extra)
        if operation == "final_evaluate":
            job["evaluation"] = job.pop("protected_evaluation_path")
            job["evaluation_hash"] = job.pop("protected_evaluation_hash")
        job["namespace"] = Path(job["job_path"]).parent.name
        atomic(job["job_path"], job)
        # Workers receive only runtime essentials, not gateway credentials or arbitrary env.
        env = {key: os.environ[key] for key in ("PATH", "HOME", "SYSTEMROOT", "WINDIR", "TMPDIR", "TEMP", "TMP") if key in os.environ}
        env.update(PYTHONPATH=os.pathsep.join([str(integrations.REPO), str(integrations.REPO/"CodeJudge/src")]),
                   HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false", OMP_NUM_THREADS="2")
        proc = subprocess.Popen([sys.executable, "-m", "training_lab.worker", job["job_path"]], cwd=integrations.REPO,
                                env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        started = time.monotonic(); position = 0; last_step = 0; last_tokens = 0; memory_sample = 0.0
        limit = min(run["manifest"]["config"]["budget"]["max_seconds"], job.get("job_timeout_seconds", 3600))
        try:
            while True:
                current = self.store.get(run_id)
                if current["state"] == "CANCELLED": raise ValueError("CANCELLED")
                flag = self.external_cancel_events.get(self.active)
                if flag is not None and flag.is_set(): raise ValueError("CANCELLED")
                if time.monotonic()-started > limit: raise ValueError("WORKER_RUNTIME_BUDGET_EXCEEDED")
                self._budget(current, include_duration=operation not in {"final_evaluate", "compiler_network"})
                if time.monotonic()-memory_sample > .25:
                    memory_sample = time.monotonic()
                    memory = resident_bytes(proc.pid)
                    if memory is not None and memory > current["manifest"]["config"]["budget"]["max_memory_bytes"]:
                        raise ValueError("WORKER_MEMORY_BUDGET_EXCEEDED")
                progress = Path(job["progress"])
                if progress.exists():
                    if progress.stat().st_size > 2*1024*1024: raise ValueError("TELEMETRY_BUDGET_EXCEEDED")
                    with progress.open() as stream:
                        stream.seek(position)
                        while True:
                            offset = stream.tell(); line = stream.readline()
                            if not line or not line.endswith("\n"): stream.seek(offset); break
                            event = loads(line); fields(event, ("type", "payload"))
                            kind, payload = event["type"], event["payload"]
                            if kind == "optimizer_step":
                                fields(payload, ("step", "tokens", "training_loss", "validation_loss", "step_seconds", "gpu_memory_bytes"))
                                if payload["step"] != last_step+1: raise ValueError("REPLAYED_WORKER_EVENT")
                                bounded(payload["step"], 1, current["manifest"]["config"]["hyperparameters"]["steps"], True)
                                bounded(payload["tokens"], last_tokens, current["manifest"]["config"]["budget"]["max_tokens"], True)
                                for key in ("training_loss", "step_seconds"): bounded(payload[key], 0, 1e9)
                                if payload["validation_loss"] is not None: bounded(payload["validation_loss"], 0, 1e9)
                                if payload["gpu_memory_bytes"] is not None: bounded(payload["gpu_memory_bytes"], 0, current["manifest"]["config"]["budget"]["max_memory_bytes"], True)
                                last_step, last_tokens = payload["step"], payload["tokens"]
                                self.store.update(run_id, kind, payload, metrics=self.store.get(run_id)["metrics"]+[payload])
                            elif kind == "student_loaded":
                                fields(payload, ("trainable_parameters", "total_parameters", "tokenizer", "device"))
                                bounded(payload["trainable_parameters"], 1, 1e12, True); bounded(payload["total_parameters"], payload["trainable_parameters"], 1e13, True)
                                self.store.update(run_id, kind, payload, student=payload)
                            elif kind == "worker_paused":
                                if self.store.get(run_id)["state"] == "PAUSE_PENDING": self.store.update(run_id, kind, state="PAUSED")
                            elif kind != "worker_resumed": raise ValueError("INVALID_WORKER_EVENT")
                        position = stream.tell()
                if proc.poll() is not None: break
                time.sleep(0.03)
            result = read(job["result"])
            if proc.returncode or not result["ok"]: raise ValueError(result.get("error", "WORKER_FAILED"))
            return result["result"]
        finally:
            if proc.poll() is None:
                proc.terminate()
                try: proc.wait(timeout=5)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait(timeout=5)
            # Protected-test code and reports never persist in candidate-visible run artifacts.
            if operation == "final_evaluate": Path(job["result"]).unlink(missing_ok=True)
            if self.image and operation in {"evaluate", "research_evaluate", "final_evaluate", "compiler_network"}:
                from .isolation import cleanup_job
                cleanup_job(job["namespace"])

    def _budget(self, run, include_duration=True):
        cfg = run["manifest"]["config"]; path = self.store.path(run["run_id"])
        if directory_bytes(path) > cfg["budget"]["max_disk_bytes"]:
            raise ValueError("DISK_BUDGET_EXCEEDED")
        if include_duration and run.get("started_wall") and time.time()-run["started_wall"] > cfg["budget"]["max_seconds"]:
            raise ValueError("RUN_DURATION_BUDGET_EXCEEDED")

    def preflight(self, run_id):
        from .model_artifacts import resolve_student
        run = self.store.get(run_id); manifest = run["manifest"]; cfg = manifest["config"]
        data, _ = snapshot(beneath(self.data_root, cfg["dataset"]), beneath(self.evaluation_root, cfg["evaluation"]), require_reports=cfg["mode"] == "local_peft")
        if data != manifest["data"]: raise ValueError("DATA_CHANGED")
        if cfg.get("research") and digest(read(beneath(self.data_root, cfg["research"]))) != manifest["research"]["hash"]:
            raise ValueError("RESEARCH_SNAPSHOT_CHANGED")
        if fingerprint(beneath(self.model_root, manifest["model"]["path"])) != manifest["model"]["fingerprint"]: raise ValueError("BASE_CHANGED")
        resolved = resolve_student(self.store, cfg["model_id"], self.model_root, state_root=self.store.root)
        if resolved["starting_adapter_fingerprint"] != manifest["model"].get("starting_adapter_fingerprint"):
            raise ValueError("STARTING_ADAPTER_CHANGED")
        if cfg.get("teacher_id"):
            from .model_artifacts import resolve_controller
            resolve_controller(self.store, manifest["teacher"], self.model_root)
        from .isolation import DockerRunner
        isolation = DockerRunner(self.image).probe()
        atomic(self.store.path(run_id, "control.json"), {"action": "run"})
        env = self._worker(run_id, "environment")
        dependencies = cfg["mode"] != "local_peft" and not cfg.get("teacher_id") or all(env["dependencies"].values())
        device = cfg["hyperparameters"]["device"] != "cuda" or env["cuda"]
        enough_storage = shutil.disk_usage(self.store.root).free > cfg["budget"]["max_disk_bytes"]
        checks = {"model_unchanged": True, "data_unchanged": True, "dependencies": dependencies, "device": device,
                  "isolation": isolation.available, "free_storage": enough_storage,
                  "worker_memory_sampling": resident_bytes(os.getpid()) is not None,
                  "trainable_mode": cfg["mode"] != "scaffold"}
        result = {"checks": checks, "ready": all(checks.values()), "environment": env,
                  "isolation": dict(asdict(isolation), guarantees=sorted(isolation.guarantees)),
                  "hardware": integrations.hardware_snapshot(self.hardware), "teacher": manifest["teacher"]}
        atomic(self.store.path(run_id, "preflight.json"), result)
        self.store.update(run_id, "preflight_checked", {"checks": checks}, preflight=result)
        return result

    def _launch(self, run_id, target):
        with self.gate:
            if self.active: raise ValueError("GPU_JOB_ALREADY_ACTIVE")
            self.active = run_id
            def execute():
                try: target()
                except Exception as error:
                    current = self.store.get(run_id)
                    if current["state"] not in TERMINAL:
                        code = str(error) if isinstance(error, ValueError) and str(error).isupper() and len(str(error)) < 128 else "SUPERVISOR_OPERATION_FAILED"
                        self.store.update(run_id, "run_failed", {"code": code}, state="BUDGET_EXCEEDED" if "BUDGET" in code else "FAILED", error=code)
                finally:
                    try: self.store.export(run_id)
                    finally:
                        with self.gate: self.active = None
            thread = threading.Thread(target=execute, name="training-lab-"+run_id, daemon=True)
            self.threads[run_id] = thread; thread.start()

    def start(self, run_id):
        with self.gate:
            run = self.store.get(run_id)
            if run["state"] != "CREATED": raise ValueError("ILLEGAL_STATE_TRANSITION")
            def begin():
                self.store.update(run_id, "preflight_started", state="PREFLIGHT", started_wall=time.time())
                preflight = self.preflight(run_id)
                scaffold = run["manifest"]["config"]["mode"] == "scaffold"
                if not preflight["ready"] and not scaffold: raise ValueError("PREFLIGHT_BLOCKED")
                self.store.update(run_id, "baseline_started", state="BASELINE_EVALUATION")
                if scaffold:
                    baseline = {"metrics": {"status": "not_available", "reason": "SCAFFOLD_MODE"}, "tasks": []}
                else:
                    self._feedback_before(run_id, "baseline", run["manifest"]["model"].get("starting_adapter_fingerprint") or run["manifest"]["model"]["fingerprint"])
                    baseline = self._worker(run_id, "evaluate")
                    self._feedback_after(run_id, "baseline", baseline)
                atomic(self.store.path(run_id, "baseline/results.json"), baseline)
                atomic(self.store.path(run_id, "baseline/metrics.json"), baseline["metrics"])
                self.store.update(run_id, "baseline_recorded", baseline["metrics"], state="PROPOSAL", artifacts=["baseline/metrics.json"])
                if run["manifest"]["config"].get("research"):
                    from .research_integration import run as research_run
                    research_run(self, run_id)
                self._fixed_plan(run_id)
            self._launch(run_id, begin)
        return self.store.get(run_id)

    def analysis(self, run_id):
        """The data-scientist reading of this run's data and baseline."""
        from .data_science import analyze
        manifest = self.store.get(run_id)["manifest"]
        return analyze(manifest["data"], read(self.store.path(run_id, "baseline/metrics.json")), manifest["config"]["hyperparameters"])

    def _fixed_plan(self, run_id):
        run = self.store.get(run_id); manifest = run["manifest"]; cfg = manifest["config"]
        evidence = self._evidence_ids(run)
        plan = {"schema_version": VERSION, "plan_id": "plan_"+uuid.uuid4().hex,
                "base_id": cfg["model_id"], "base_fingerprint": manifest["model"]["fingerprint"], "dataset_hash": manifest["data"]["hash"],
                "skill_ids": manifest["data"]["skill_ids"], "evidence_ids": evidence,
                "rationale": "Manually approved fixed-plan fallback. Dataset skill labels are operator declarations; no ATHENA-directed learning is claimed.",
                "hyperparameters": cfg["hyperparameters"], "budget": cfg["budget"], "evaluation_strategy": "paired-greedy-v1", "direction": "manual_fixed_plan"}
        if cfg.get("teacher_id"):
            # Proposal inference runs after baseline inference has exited, before training.
            plan["direction"] = "local_teacher"
            from .model_artifacts import resolve_controller
            proposal = self._worker(run_id, "teacher", **resolve_controller(self.store, manifest["teacher"], self.model_root),
                                    proposal_template=plan, proposal_evidence={"analysis": self.analysis(run_id), "dataset": manifest["data"], "baseline_status": "recorded", "baseline_metrics": read(self.store.path(run_id, "baseline/metrics.json")),
                                    "objective": cfg["objective"],
                                    "development_evidence": run.get("feedback", {}).get("baseline", {"status": "not_available"}),
                                    "research": run.get("research", {"status": "not_available"}),
                                    "note": "Only approved development summaries are supplied; final/protected test contents and outcomes are withheld."})
            plan = proposal["plan"]
            if plan.get("direction") != "local_teacher": raise ValueError("TEACHER_DIRECTION_MISMATCH")
        validate_plan(plan, manifest, evidence)
        atomic(self.store.path(run_id, "plan.json"), plan)
        self.store.update(run_id, "proposal_submitted", {"plan_id": plan["plan_id"], "direction": plan["direction"]},
                          state="AWAITING_APPROVAL", plan=plan, artifacts=["plan.json"])

    def approve(self, run_id, body):
        fields(body, ("plan_id", "plan_hash"))
        with self.gate:
            run = self.store.get(run_id)
            if run["state"] != "AWAITING_APPROVAL": raise ValueError("ILLEGAL_STATE_TRANSITION")
            validate_plan(run["plan"], run["manifest"], self._evidence_ids(run))
            if body["plan_id"] != run["plan"]["plan_id"] or body["plan_hash"] != digest(run["plan"]): raise ValueError("STALE_APPROVAL")
            if run["manifest"]["config"]["mode"] == "scaffold": raise ValueError("SCAFFOLD_TRAINING_UNAVAILABLE")
            if self.active: raise ValueError("GPU_JOB_ALREADY_ACTIVE")
            self.store.update(run_id, "plan_approved", body, approval=dict(body, timestamp=now()))
            self._launch(run_id, lambda: self._train(run_id))
        return self.store.get(run_id)

    def _train(self, run_id):
        run = self.store.get(run_id)
        self._budget(run)
        if not self.preflight(run_id)["ready"]: raise ValueError("PREFLIGHT_BLOCKED")
        self.store.update(run_id, "data_preparation_started", state="DATA_PREPARATION")
        if digest(read(self.store.path(run_id, "datasets/snapshot.json"))) != run["manifest"]["data"]["hash"]: raise ValueError("SNAPSHOT_CHANGED")
        self.store.update(run_id, "training_worker_started", state="TRAINING")
        checkpoint = self._worker(run_id, "train")
        if checkpoint is None: raise ValueError("TRAINING_CANCELLED")
        # A pause can arrive just after the worker's final safe step.
        if self.store.get(run_id)["state"] == "PAUSE_PENDING": self.store.update(run_id, "worker_paused", state="PAUSED")
        while self.store.get(run_id)["state"] == "PAUSED":
            self._budget(self.store.get(run_id)); time.sleep(.05)
        self.store.update(run_id, "checkpoint_written", checkpoint, state="CHECKPOINT_VALIDATION", artifacts=["candidate/checkpoint_manifest.json"])
        adapter = str(self.store.path(run_id, "candidate/adapter"))
        reloaded = self._worker(run_id, "reload", load_adapter=adapter)
        if not reloaded["reload_verified"]: raise ValueError("CHECKPOINT_RELOAD_FAILED")
        if fingerprint(beneath(self.model_root, run["manifest"]["model"]["path"])) != run["manifest"]["model"]["fingerprint"]: raise ValueError("BASE_CHANGED")
        self.store.update(run_id, "checkpoint_reload_verified", reloaded, state="VALIDATION_EVALUATION")
        self._feedback_before(run_id, "candidate", checkpoint["adapter_fingerprint"])
        candidate = self._worker(run_id, "evaluate", load_adapter=adapter)
        self._feedback_after(run_id, "candidate", candidate)
        atomic(self.store.path(run_id, "candidate/results.json"), candidate)
        atomic(self.store.path(run_id, "candidate/metrics.json"), candidate["metrics"])
        self.store.update(run_id, "evaluation_completed", candidate["metrics"], state="COMPARISON", artifacts=["candidate/metrics.json"])
        baseline = read(self.store.path(run_id, "baseline/results.json"))
        from .comparison import compare
        evaluation = self._evaluation(run)
        comparison = dict(compare(baseline, candidate, [t["id"] for t in evaluation["tasks"]]),
                          fixed_control={"status": "not_run"}, direction=run["plan"]["direction"], fixture=run["fixture"],
                          limitations=run["manifest"]["limitations"])
        atomic(self.store.path(run_id, "comparison/metrics.json"), comparison)
        atomic(self.store.path(run_id, "comparison/plots.json"), {"series": self.store.get(run_id)["metrics"]})
        feedback = self.store.get(run_id).get("feedback", {})
        if all(feedback.get(branch, {}).get("status") == "available" for branch in ("baseline", "candidate")):
            experience = self._feedback_bridge().experience(run_id=run_id,
                controller_id=run["manifest"]["config"].get("teacher_id", "manual-fixed-plan"),
                baseline_ticket_id=feedback["baseline"]["ticket_id"], candidate_ticket_id=feedback["candidate"]["ticket_id"],
                plan_id=run["plan"]["plan_id"])
            feedback = dict(feedback, controller_experience=experience)
            atomic(self.store.path(run_id, "feedback/summary.json"), feedback)
            self.store.update(run_id, "controller_experience_recorded", {"training_eligible": False}, feedback=feedback)
        self.store.update(run_id, "comparison_completed", {"delta": comparison["delta"]}, state="COMPLETE", comparison=comparison)

    def command(self, run_id, action, body):
        identifier(run_id)
        if action == "start": fields(body, ()); return self.start(run_id)
        if action == "approve": return self.approve(run_id, body)
        if action == "plan":
            fields(body, ("plan",))
            with self.gate:
                if self.active: raise ValueError("GPU_JOB_ALREADY_ACTIVE")
                run = self.store.get(run_id)
                if run["state"] != "AWAITING_APPROVAL" or run["plan"]["direction"] != "manual_fixed_plan":
                    raise ValueError("MANUAL_AWAITING_PLAN_REQUIRED")
                plan = validate_plan(body["plan"], run["manifest"], self._evidence_ids(run))
                if plan["direction"] != "manual_fixed_plan": raise ValueError("MANUAL_PLAN_DIRECTION_REQUIRED")
                atomic(self.store.path(run_id, "plan.json"), plan)
                return self.store.update(run_id, "plan_edited", {"plan_id": plan["plan_id"]}, plan=plan, approval=None)
        fields(body, ())
        with self.gate:
            run = self.store.get(run_id); state = run["state"]
            if action == "cancel":
                if state in TERMINAL: raise ValueError("ILLEGAL_STATE_TRANSITION")
                atomic(self.store.path(run_id, "control.json"), {"action": "cancel"})
                return self.store.update(run_id, "cancellation_requested", state="CANCELLED")
            if action == "pause":
                if state != "TRAINING": raise ValueError("PAUSE_ONLY_AT_TRAINING_STEP")
                atomic(self.store.path(run_id, "control.json"), {"action": "pause"})
                return self.store.update(run_id, "pause_requested", state="PAUSE_PENDING", resume_state=state)
            if action == "resume":
                if state != "PAUSED": raise ValueError("ILLEGAL_STATE_TRANSITION")
                atomic(self.store.path(run_id, "control.json"), {"action": "run"})
                return self.store.update(run_id, "resume_requested", state=run["resume_state"], resume_state=None)
            if action == "reject":
                if state != "AWAITING_APPROVAL": raise ValueError("ILLEGAL_STATE_TRANSITION")
                return self.store.update(run_id, "plan_rejected", state="PROPOSAL", plan=None, approval=None)
            if action == "propose":
                if state != "PROPOSAL": raise ValueError("ILLEGAL_STATE_TRANSITION")
                self._fixed_plan(run_id); return self.store.get(run_id)
            if action == "promote":
                if state != "COMPLETE" or not run["comparison"]: raise ValueError("VALIDATED_CANDIDATE_REQUIRED")
                if run["comparison"].get("comparable") is not True: raise ValueError("CONCLUSIVE_EVALUATION_REQUIRED")
                checkpoint = read(self.store.path(run_id, "candidate/checkpoint_manifest.json"))
                if fingerprint(self.store.path(run_id, "candidate/adapter")) != checkpoint["adapter_fingerprint"]:
                    raise ValueError("CANDIDATE_CHANGED")
                record = {"model_id": "candidate_"+run_id, "kind": "candidate", "role": "student", "continuation": "requires_new_approval",
                          "base_id": run["manifest"]["model"]["model_id"],
                          "adapter": str(self.store.path(run_id, "candidate/adapter")), "checkpoint": checkpoint, "promoted_at": now()}
                self.store.register(record)
                return self.store.update(run_id, "candidate_promoted", {"model_id": record["model_id"]})
        raise ValueError("UNKNOWN_COMMAND")

    def status(self, run_id):
        run = self.store.get(run_id)
        run["plan_hash"] = digest(run["plan"]) if run["plan"] else None
        active_phase = run["resume_state"] if run["state"] in {"PAUSED", "PAUSE_PENDING"} else run["state"]
        visited = self.store.visited(run_id)
        run["phase_map"] = [{"phase": p, "status": "active" if p == active_phase else
                             "completed" if p in visited else "planned"} for p in PHASES]
        return run

    def close(self):
        with self.gate:
            if self.active:
                if self.active in self.external_cancellations:
                    try: self.external_cancellations[self.active]()
                    except ValueError: pass  # Already finished between the check and the cancel.
                else:
                    run = self.store.get(self.active)
                    if run["state"] not in TERMINAL: self.command(self.active, "cancel", {})
        for thread in list(self.threads.values()): thread.join(timeout=20)
