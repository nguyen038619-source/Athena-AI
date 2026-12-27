"""Shared pre-training operations behind the existing authenticated gateway."""
import threading
import uuid
from pathlib import Path
from .contracts import VERSION, beneath, bounded, fields, identifier, read
from .storage import atomic, now


MAX_SEQUENCE = 2048  # Same ceiling as the trainer, so passing QA means a record is trainable.


class FixtureTokenizer:
    is_test_fixture = True
    name_or_path = "fixture-ascii"
    def __call__(self, text, add_special_tokens=True):
        return {"input_ids": [ord(c) for c in text]}


class PipelineService:
    def __init__(self, lab):
        self.lab = lab
        self._controller = None

    def controller(self):
        if self._controller is None:
            from .controller_training import ControllerTrainingService
            self._controller = ControllerTrainingService(self.lab.store, self.lab.model_root, self.lab.data_root,
                self.lab.store.root/"controller_training", evaluation_root=self.lab.evaluation_root)
        return self._controller

    def tokenizer(self, body):
        if body.get("fixture_tokenizer") is True: return FixtureTokenizer()
        if not body.get("tokenizer_model_id"): return None
        model = self.lab.store.model(body["tokenizer_model_id"])
        if model.get("backend") != "local_peft": raise ValueError("REAL_TOKENIZER_MODEL_REQUIRED")
        try:
            from transformers import AutoTokenizer
        except ImportError as error: raise ValueError("TOKENIZER_RUNTIME_UNAVAILABLE") from error
        return AutoTokenizer.from_pretrained(str(beneath(self.lab.model_root, model["path"])), local_files_only=True, trust_remote_code=False)

    def prepare_data(self, body):
        fields(body, (), ("name", "fixture_tokenizer", "tokenizer_model_id", "sequence_length", "verify_student"))
        name = identifier(body.get("name", "prepared"))
        from .datasets import prepare_demo
        runner = None
        if body.get("verify_student") is True:
            from .isolation import DockerRunner
            runner = DockerRunner(self.lab.image)
            runner.probe()
        with self.lab.gate:
            if self.lab.active: raise ValueError("GPU_JOB_ALREADY_ACTIVE")
            sequence = bounded(body.get("sequence_length", MAX_SEQUENCE), 16, MAX_SEQUENCE, True)
            return prepare_demo(self.lab.data_root/name, self.lab.evaluation_root/name, runner=runner,
                                tokenizer=self.tokenizer(body), sequence_length=sequence)

    def dataset(self, operation, body):
        fields(body, ("path", "role"), ("destination", "fixture_tokenizer", "tokenizer_model_id", "sequence_length"))
        from .datasets import validate_dataset, validate_export, dataset_manifest, export_dataset
        source = beneath(self.lab.data_root, body["path"])
        if body["role"] not in {"student", "controller"}: raise ValueError("INVALID_DATASET_ROLE")
        sequence = bounded(body.get("sequence_length", MAX_SEQUENCE), 16, MAX_SEQUENCE, True)
        if operation not in {"validate", "manifest", "export"}: raise ValueError("UNKNOWN_DATASET_ACTION")
        if operation == "manifest": return dataset_manifest(source)
        if operation == "export":
            if "destination" not in body: raise ValueError("DATASET_DESTINATION_REQUIRED")
            return export_dataset(source, beneath(self.lab.data_root, body["destination"]), role=body["role"],
                                  tokenizer=self.tokenizer(body), sequence_length=sequence)
        value = read(source)
        validator = validate_export if "role" in value and source.name == "export.json" else validate_dataset
        return validator(source, role=body["role"], tokenizer=self.tokenizer(body), sequence_length=sequence)

    def readiness(self, body):
        fields(body, (), ("controller_id", "student_id"))
        from .preflight import readiness
        with self.lab.gate:
            if self.lab.active: raise ValueError("GPU_JOB_ALREADY_ACTIVE")
            result = readiness(self.lab, **body)
        atomic(self.lab.store.root/"readiness.json", result)
        return result

    def schedule(self, label, callback, cancel):
        with self.lab.gate:
            if self.lab.active: raise ValueError("GPU_JOB_ALREADY_ACTIVE")
            self.lab.active = label
            self.lab.external_cancellations[label] = cancel
            def execute():
                try: callback()
                finally:
                    with self.lab.gate:
                        self.lab.active = None
                        self.lab.external_cancellations.pop(label, None)
                        self.lab.external_cancel_events.pop(label, None)
            thread = threading.Thread(target=execute, name=label, daemon=True)
            self.lab.threads[label] = thread; thread.start()

    def controller_action(self, study_id, action, body):
        identifier(study_id)
        service = self.controller()
        if action == "approve": return service.approve(study_id, body)
        if action == "promote": return service.promote(study_id, body)
        if action == "cancel": fields(body, ()); return service.cancel(study_id)
        if action == "start":
            fields(body, ("preparation_hash", "execute"))
            if body["execute"] is not True: raise ValueError("EXPLICIT_CONTROLLER_START_REQUIRED")
            # Report refusals to the caller instead of losing them in the background thread.
            status = service.status(study_id)
            if status["state"] != "APPROVED": raise ValueError("CONTROLLER_APPROVAL_REQUIRED")
            if body["preparation_hash"] != status["preparation_hash"]: raise ValueError("STALE_CONTROLLER_APPROVAL")
            if not status["preflight"]["dependencies_available"]: raise ValueError("CONTROLLER_DEPENDENCIES_UNAVAILABLE")
            self.schedule("controller-"+study_id, lambda:service.start(study_id, {"preparation_hash":body["preparation_hash"]}, execute=True),
                          lambda:service.cancel(study_id))
            return {"study_id": study_id, "status": "scheduled", "role": "controller"}
        if action == "evaluate":
            fields(body, ())
            if service.status(study_id)["state"] != "TRAINED_PENDING_EVALUATION": raise ValueError("TRAINED_CONTROLLER_REQUIRED")
            self.schedule("controller-eval-"+study_id, lambda:service.evaluate(study_id), lambda:service.cancel(study_id))
            return {"study_id": study_id, "status": "scheduled", "operation": "controller_evaluation"}
        raise ValueError("UNKNOWN_CONTROLLER_ACTION")

    def tool_call(self, body):
        fields(body, ("actor", "tool", "arguments"), ("scope", "acquisition_scope", "acquisition_budget"))
        from .agent_tools import Actor, ToolRouter, ToolScope, AgentSession
        actor = Actor.from_dict(body["actor"])
        if actor.actor_type == "local_controller": raise ValueError("LOCAL_CONTROLLER_ATTRIBUTION_REQUIRES_MODEL_RUNTIME")
        acquirer = None
        if "acquisition_scope" in body:
            from .acquisition import AcquisitionScope, AcquisitionBudget, GitHubAcquirer
            acquirer = GitHubAcquirer(AcquisitionScope.from_dict(body["acquisition_scope"]), AcquisitionBudget.from_dict(body.get("acquisition_budget", {})))
        scope = ToolScope.from_dict(body["scope"]) if "scope" in body else None
        session = AgentSession(ToolRouter(self.lab, actor, scope=scope, acquirer=acquirer), max_steps=1, max_seconds=30)
        result = session.invoke(body["tool"], body["arguments"])
        session_id = "tools_"+uuid.uuid4().hex
        result = dict(result, session_id=session_id, recorded_at=now(), production_training_started=False)
        atomic(self.lab.store.root/"agent_sessions"/(session_id+".json"), result)
        return result

    def start_agent(self, body):
        fields(body, ("run_id", "controller_id"), ("max_steps", "max_seconds"))
        from .agent_tools import Actor, ToolRouter, AgentSession
        from .model_artifacts import resolve_controller
        run = self.lab.store.get(body["run_id"]); model = self.lab.store.model(body["controller_id"])
        if model.get("role") != "teacher" or model.get("backend") != "local_peft": raise ValueError("LOCAL_CONTROLLER_REQUIRED")
        max_steps = bounded(body.get("max_steps", 8), 1, 16, True); max_seconds = bounded(body.get("max_seconds", 60), 1, 300)
        session_id = "agent_"+uuid.uuid4().hex
        output = self.lab.store.root/"agent_sessions"/(session_id+".json")
        cancelled = threading.Event()
        def execute():
            try:
                actor = Actor.from_dict({"actor_type": "local_controller", "actor_id": session_id, "model_id": body["controller_id"]})
                session = AgentSession(ToolRouter(self.lab, actor), max_steps=max_steps, max_seconds=max_seconds, cancel=cancelled)
                def callback(context):
                    return self.lab._worker(body["run_id"], "agent_turn", **resolve_controller(self.lab.store, model, self.lab.model_root),
                        agent_context=context, job_timeout_seconds=max_seconds)["action"]
                callback.model_id = body["controller_id"]
                result = session.run(callback, objective=run["manifest"]["config"]["objective"], context={"run_id":body["run_id"]})
                atomic(output, dict(result, session_id=session_id, weights_changed=False))
            except Exception as error:
                code = str(error) if isinstance(error, ValueError) and str(error).isupper() else "AGENT_RUNTIME_UNAVAILABLE"
                atomic(output, {"session_id":session_id, "status":"unavailable", "error":code, "weights_changed":False})
        with self.lab.gate:
            if self.lab.active: raise ValueError("GPU_JOB_ALREADY_ACTIVE")
            atomic(output, {"session_id": session_id, "status": "scheduled", "weights_changed": False})
            self.lab.external_cancel_events[session_id] = cancelled
            self.schedule(session_id, execute, cancelled.set)
        return {"session_id":session_id, "status":"scheduled", "weights_changed":False}

    def session(self, session_id):
        identifier(session_id)
        path = beneath(self.lab.store.root, "agent_sessions/"+session_id+".json")
        if not path.is_file(): raise ValueError("AGENT_SESSION_NOT_FOUND")
        return read(path)

    def cancel_session(self, session_id):
        identifier(session_id)
        flag = self.lab.external_cancel_events.get(session_id)
        if flag is None: raise ValueError("AGENT_SESSION_NOT_ACTIVE")
        flag.set(); return {"session_id": session_id, "status": "cancelling"}

    def studies(self):
        root = self.controller().root
        rows = [read(p) for p in sorted(root.glob("controller_*/status.json"))]
        return [{k: r.get(k) for k in ("study_id", "state", "fixture", "base_model_id", "preparation_hash", "error")} for r in rows]

    def protected(self):
        from .evaluation import ProtectedEvaluation
        return ProtectedEvaluation(self.lab.store.root, self.lab.evaluation_root)

    def compiler_network(self, run_id):
        """Give a finished student its compiler tool network. Development tasks only; weights stay unchanged."""
        from .comparison import compare
        from .contracts import fingerprint
        run = self.lab.store.get(run_id)
        if run["state"] != "COMPLETE": raise ValueError("COMPLETED_STUDENT_RUN_REQUIRED")
        checkpoint = read(self.lab.store.path(run_id, "candidate/checkpoint_manifest.json"))
        adapter = self.lab.store.path(run_id, "candidate/adapter")
        if fingerprint(adapter) != checkpoint["adapter_fingerprint"]: raise ValueError("CANDIDATE_CHANGED")
        label = "compiler-"+run_id; cancelled = threading.Event()
        def execute():
            try:
                results = self.lab._worker(run_id, "compiler_network", load_adapter=str(adapter)); made = results.pop("compiler_network")
                compared = compare(read(self.lab.store.path(run_id, "candidate/results.json")), results, [t["id"] for t in self.lab._evaluation(run)["tasks"]])
                if fingerprint(adapter) != checkpoint["adapter_fingerprint"]: raise ValueError("CANDIDATE_CHANGED")
                atomic(self.lab.store.path(run_id, "tools/compiler_network.json"), dict(made["weights"], adapter_fingerprint=checkpoint["adapter_fingerprint"]))
                atomic(self.lab.store.path(run_id, "tools/results.json"), results)
                traces = [t["compiler_tool"] for t in results["tasks"] if "compiler_tool" in t]
                receipt = dict(made["summary"], status="completed", student_alone=compared["baseline"], with_tool=compared["candidate"], comparable=compared["comparable"],
                               delta=compared["delta"], repairs_tried=sum(t["attempted"] for t in traces), repairs_kept=sum(t["repaired"] for t in traces), split="development")
            except Exception as error:
                receipt = {"status": "failed", "error": str(error) if isinstance(error, ValueError) and str(error).isupper() else "COMPILER_NETWORK_FAILED"}
            self.lab.store.update(run_id, "compiler_network_finished", {"status": receipt["status"]}, compiler_network=receipt)
        with self.lab.gate:
            if self.lab.active: raise ValueError("GPU_JOB_ALREADY_ACTIVE")
            self.lab.external_cancel_events[label] = cancelled
            self.schedule(label, execute, cancelled.set)
        return {"run_id": run_id, "status": "scheduled"}

    def final_evaluate(self, run_id, body):
        fields(body, ("protocol_id", "expected_hash", "execute"))
        if body["execute"] is not True: raise ValueError("EXPLICIT_FINAL_EVALUATION_REQUIRED")
        run = self.lab.store.get(run_id)
        if run["state"] != "COMPLETE": raise ValueError("COMPLETED_STUDENT_RUN_REQUIRED")
        service = self.protected(); protocol, tasks = service.protocol(body["protocol_id"])
        training = read(self.lab.store.path(run_id, "datasets/snapshot.json"))
        forbidden = {r["family"] for r in training["records"]} | {t["family"] for t in self.lab._evaluation(run)["tasks"]}
        if forbidden & {t["family"] for t in tasks["tasks"]}: raise ValueError("PROTECTED_FAMILY_LEAKAGE")
        if len(tasks["tasks"]) > run["manifest"]["config"]["budget"]["max_samples"]: raise ValueError("PROTECTED_SAMPLE_BUDGET_EXCEEDED")
        checkpoint = read(self.lab.store.path(run_id, "candidate/checkpoint_manifest.json"))
        from .contracts import fingerprint
        adapter = self.lab.store.path(run_id, "candidate/adapter")
        if fingerprint(adapter) != checkpoint["adapter_fingerprint"]: raise ValueError("CANDIDATE_CHANGED")
        with self.lab.gate:
            if self.lab.active: raise ValueError("GPU_JOB_ALREADY_ACTIVE")
            claim = service.claim(model_id=run["manifest"]["config"]["model_id"], checkpoint_id=checkpoint["adapter_fingerprint"],
                                  protocol_id=body["protocol_id"], expected_hash=body["expected_hash"])
            label = "final-"+run_id; cancelled = threading.Event(); self.lab.external_cancel_events[label] = cancelled
            def execute():
                try:
                    results = self.lab._worker(run_id, "final_evaluate", load_adapter=str(adapter),
                        protected_evaluation_path=str(beneath(self.lab.evaluation_root, protocol["path"])), protected_evaluation_hash=protocol["hash"])
                    receipt = service.complete(claim, results)
                except Exception as error:
                    code = str(error) if isinstance(error, ValueError) and str(error).isupper() else "PROTECTED_EVALUATION_FAILED"
                    receipt = service.fail(claim, code)
                self.lab.store.update(run_id, "protected_evaluation_finished", {"status":receipt["status"], "feedback_allowed":False}, final_evaluation=receipt)
            self.schedule(label, execute, cancelled.set)
        return {"run_id":run_id, "status":"scheduled", "split":"protected_test", "feedback_allowed":False}
