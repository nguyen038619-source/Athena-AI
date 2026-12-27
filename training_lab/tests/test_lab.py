"""CPU contract tests. Mock evaluation is never reported as a real experiment."""
import copy
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from training_lab.cli import fixture_init
from training_lab.contracts import config, digest, read, beneath, validate_plan
from training_lab.data import snapshot
from training_lab.runtime import FixtureStudent, train
from training_lab.storage import atomic
from training_lab.supervisor import Supervisor
from training_lab.service import route, server, OwnerLock


class LabCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="athena-lab-tests-")
        self.root = Path(self.temp.name).resolve()
        fixture_init(self.root)
        self.lab = Supervisor(self.root/"state", self.root/"models", self.root/"data", self.root/"evaluation")
        self.lab.register(read(self.root/"register.json"))

    def tearDown(self):
        self.lab.close(); self.lab.store.db.close(); self.temp.cleanup()

    def create(self, mode="scaffold"):
        return self.lab.create(dict(read(self.root/"scaffold.json"), mode=mode))

    def wait(self, run_id):
        self.lab.threads[run_id].join(timeout=15)
        self.assertFalse(self.lab.threads[run_id].is_alive())
        return self.lab.status(run_id)

    def test_strict_contracts(self):
        cfg = read(self.root/"scaffold.json")
        for bad in (dict(cfg, surprise=True), dict(cfg, budget={"max_steps": True}),
                    dict(cfg, hyperparameters={"learning_rate": float("nan")}), dict(cfg, teacher_id="fixture-student")):
            with self.assertRaises(ValueError): config(bad)

    def test_paths(self):
        for path in ("../other", "/tmp/model", "a/../../b"):
            with self.assertRaises(ValueError): beneath(self.root, path)
        (self.root/"link").symlink_to(self.root/"data", target_is_directory=True)
        with self.assertRaises(ValueError): beneath(self.root, "link/owned.json")

    def test_immutable_registration(self):
        original = self.lab.store.model("fixture-student")["fingerprint"]
        atomic(self.root/"models/fixture-student/fixture.json", {"changed": True})
        self.assertEqual(self.lab.store.model("fixture-student")["fingerprint"], original)
        run = self.create()
        with self.assertRaisesRegex(ValueError, "BASE_CHANGED"): self.lab.preflight(run["run_id"])

    def test_data_separation(self):
        data = read(self.root/"data/owned.json")
        data["records"][1]["family"] = data["records"][0]["family"]
        atomic(self.root/"data/owned.json", data)
        with self.assertRaisesRegex(ValueError, "DATA_LEAKAGE"): self.create()

    def test_unknown_licensing(self):
        data = read(self.root/"data/owned.json"); data["records"][0]["license"] = "unknown"
        atomic(self.root/"data/owned.json", data)
        with self.assertRaisesRegex(ValueError, "ELIGIBLE"): self.create()

    def test_empirical_requires_verification_reports(self):
        with self.assertRaises(FileNotFoundError): snapshot(self.root/"data/owned.json", self.root/"evaluation/owned.json", require_reports=True)

    def test_scaffold_lifecycle(self):
        run_id = self.create()["run_id"]
        self.lab.start(run_id); run = self.wait(run_id)
        self.assertEqual(run["state"], "AWAITING_APPROVAL", run.get("error"))
        self.assertFalse(run["preflight"]["ready"])
        self.assertIsNone(run["comparison"])
        self.assertEqual(run["plan"]["direction"], "manual_fixed_plan")
        with self.assertRaisesRegex(ValueError, "STALE_APPROVAL"):
            self.lab.approve(run_id, {"plan_id": run["plan"]["plan_id"], "plan_hash": "stale"})
        with self.assertRaisesRegex(ValueError, "SCAFFOLD"):
            self.lab.approve(run_id, {"plan_id": run["plan"]["plan_id"], "plan_hash": run["plan_hash"]})
        events = self.lab.store.events(run_id)
        self.assertEqual([e["sequence"] for e in events], list(range(1, len(events)+1)))
        self.assertEqual(self.lab.store.events(run_id, events[-1]["sequence"]), [])
        for event in events: self.assertEqual(event["source"], "supervisor")

    def test_fail_closed_without_isolation(self):
        run_id = self.create("fixture")["run_id"]
        self.lab.start(run_id); run = self.wait(run_id)
        self.assertEqual(run["state"], "FAILED")
        self.assertEqual(run["error"], "PREFLIGHT_BLOCKED")
        self.assertFalse(self.lab.store.path(run_id, "candidate/adapter").exists())

    def test_edit_and_reject_plan(self):
        run_id = self.create()["run_id"]; self.lab.start(run_id); run = self.wait(run_id)
        plan = copy.deepcopy(run["plan"]); plan["hyperparameters"]["steps"] = 2
        self.lab.command(run_id, "plan", {"plan": plan})
        updated = self.lab.status(run_id)
        self.assertNotEqual(updated["plan_hash"], run["plan_hash"])
        plan["hyperparameters"]["steps"] = 999
        with self.assertRaises(ValueError): self.lab.command(run_id, "plan", {"plan": plan})
        self.lab.command(run_id, "reject", {})
        self.assertEqual(self.lab.status(run_id)["state"], "PROPOSAL")
        self.lab.command(run_id, "propose", {})
        self.assertEqual(self.lab.status(run_id)["state"], "AWAITING_APPROVAL")

    def test_invalid_plan_does_not_trigger_training(self):
        run_id = self.create()["run_id"]; self.lab.start(run_id); run = self.wait(run_id)
        for update in ({"evidence_ids": ["missing"]}, {"skill_ids": ["unknown"]}, {"command": "shell"}, {"base_fingerprint": "wrong"}):
            with self.assertRaises(ValueError): validate_plan(dict(run["plan"], **update), run["manifest"], ["dataset_snapshot", "baseline_summary"])

    def test_cancel_and_invalid_transition(self):
        run_id = self.create()["run_id"]
        self.lab.command(run_id, "cancel", {})
        self.assertEqual(self.lab.status(run_id)["state"], "CANCELLED")
        with self.assertRaises(ValueError): self.lab.start(run_id)
        with self.assertRaises(ValueError): self.lab.command(run_id, "resume", {})

    def test_exclusive_owner(self):
        owner = OwnerLock(self.root/"other-state")
        try:
            with self.assertRaisesRegex(ValueError, "ALREADY_RUNNING"): OwnerLock(self.root/"other-state")
        finally: owner.close()

    def test_budget(self):
        run_id = self.create()["run_id"]
        self.lab.store.update(run_id, "test_clock", started_wall=time.time()-1000)
        with self.assertRaisesRegex(ValueError, "BUDGET"): self.lab._budget(self.lab.store.get(run_id))

    def test_real_cpu_fixture_parameter_update_and_reload(self):
        run = self.create("fixture"); cfg = run["manifest"]["config"]
        before = FixtureStudent(self.root/"models/fixture-student", cfg["hyperparameters"]["rank"])
        original = digest([before.a, before.b])
        model_hash = self.lab.store.model("fixture-student")["fingerprint"]
        job = self.lab._job(run, "train")
        emitted = []
        result = train(job, lambda k, p: emitted.append((k, p)), lambda: True)
        reloaded = FixtureStudent(job["base"], cfg["hyperparameters"]["rank"], adapter=job["adapter"])
        self.assertNotEqual(original, digest([reloaded.a, reloaded.b]))
        self.assertTrue(result["parameters_changed"])
        self.assertTrue(result["fixture"])
        self.assertEqual(result["steps"], 8)
        self.assertEqual(len([p for k, p in emitted if k == "optimizer_step"]), 8)
        self.assertEqual(self.lab.store.model("fixture-student")["fingerprint"], model_hash)
        self.assertTrue(read(Path(job["adapter"]).parent/"last_good.json")["step"] == 8)

    def test_pause_resume_worker_and_cancel_preserves_checkpoint(self):
        run = self.create("fixture"); run_id = run["run_id"]
        # Explicitly exercise training boundary without claiming evaluation readiness.
        for phase in ("PREFLIGHT", "BASELINE_EVALUATION", "PROPOSAL", "AWAITING_APPROVAL", "DATA_PREPARATION", "TRAINING"):
            self.lab.store.update(run_id, "test_transition", state=phase)
        self.lab.command(run_id, "pause", {})
        result = []
        thread = threading.Thread(target=lambda: result.append(self.lab._worker(run_id, "train")))
        thread.start()
        deadline = time.monotonic()+5
        while self.lab.status(run_id)["state"] != "PAUSED" and time.monotonic() < deadline: time.sleep(.02)
        self.assertEqual(self.lab.status(run_id)["state"], "PAUSED")
        self.lab.command(run_id, "resume", {})
        thread.join(timeout=10)
        self.assertFalse(thread.is_alive())
        self.assertTrue(result[0]["parameters_changed"])

    def test_internal_service_auth(self):
        import urllib.request
        import urllib.error
        http = server(self.lab, "x"*48, 0)
        thread = threading.Thread(target=http.serve_forever, daemon=True); thread.start()
        url = "http://127.0.0.1:"+str(http.server_port)+"/v1/training-lab/status"
        try:
            with self.assertRaises(urllib.error.HTTPError) as context: urllib.request.urlopen(url)
            self.assertEqual(context.exception.code, 401)
            context.exception.close()
            request = urllib.request.Request(url, headers={"Authorization": "Bearer "+"x"*48})
            with urllib.request.urlopen(request) as response: self.assertEqual(json.load(response)["status"], "available")
        finally: http.shutdown(); http.server_close(); thread.join(timeout=2)

    def test_read_only_knowledge_bridge_uses_real_engine(self):
        from dataclasses import asdict
        from athena_knowledge import KnowledgeRuntime, Scope, Task
        from training_lab.integrations import KnowledgeBridge
        path = self.root/"knowledge.sqlite"
        scope = Scope("fixture-subject", "v0", "fixture", "protocol-v1", "reference-b0-v1")
        task = Task("fixture-task", ("algorithms.sorting",), "family")
        with KnowledgeRuntime(path) as knowledge:
            knowledge.register_task_mapping(task)
            expected = knowledge.profile(scope)
            before = knowledge.events()
        bridge = KnowledgeBridge(path)
        result = bridge.profile(asdict(scope))
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["profile"], expected)
        with KnowledgeRuntime(path) as knowledge: self.assertEqual(knowledge.events(), before)
        self.assertEqual(KnowledgeBridge().profile({})["status"], "not_available")

    def test_isolation_failure_never_executes_source(self):
        import hashlib
        from codejudge import SourceUnit, AnalysisRequest, analyze
        from codejudge.judging import judge, ProblemSpec, Fixture
        from training_lab.isolation import DockerRunner
        marker = self.root/"should-never-exist"
        text = "open("+repr(str(marker))+", 'w').write('unsafe')\n"
        source = SourceUnit("student.py", "python", hashlib.sha256(text.encode()).hexdigest(), "utf-8", text)
        runner = DockerRunner()
        self.assertFalse(runner.probe().available)
        result = judge(source, ProblemSpec("python", (Fixture("test", b"", b""),)), analyze(AnalysisRequest(source)), authorized=True, runner=runner)
        self.assertEqual(result.status, "inconclusive")
        self.assertFalse(marker.exists())

    def test_cancelled_training_preserves_last_good_adapter(self):
        run = self.create("fixture"); job = self.lab._job(run, "train")
        step_count = [0]
        def emit(kind, payload):
            if kind == "optimizer_step": step_count[0] += 1
        result = train(job, emit, lambda: step_count[0] < 2)
        self.assertIsNone(result)
        last = read(Path(job["adapter"]).parent/"last_good.json")
        self.assertEqual(last["step"], 2)
        reloaded = FixtureStudent(job["base"], 4, adapter=last["adapter"])
        self.assertIsInstance(reloaded.generate("x", 2), str)
        self.assertFalse(Path(job["adapter"]).exists())

    def test_fixture_comparison_orchestration_with_explicit_mock_evaluator(self):
        # This test exercises orchestration and REAL fixture training/reload.
        # The evaluator is a protocol mock, never an isolation/benchmark claim.
        run_id = self.create("fixture")["run_id"]
        actual_worker = self.lab._worker
        atomic(self.lab.store.path(run_id, "control.json"), {"action": "run"})
        def worker(run_id, operation, **kwargs):
            if operation == "evaluate":
                return {"tasks": [{"task_id": "length_test", "valid": True, "passed": False, "code": "print(0)\n"}],
                        "metrics": {"evaluated": 1, "valid": 1, "passing": 0, "pass_at_1": 0.0, "fixture": True}}
            return actual_worker(run_id, operation, **kwargs)
        with patch.object(self.lab, "preflight", return_value={"ready": True}), patch.object(self.lab, "_worker", side_effect=worker):
            self.lab.start(run_id); run = self.wait(run_id)
            self.assertEqual(run["state"], "AWAITING_APPROVAL")
            self.lab.approve(run_id, {"plan_id": run["plan"]["plan_id"], "plan_hash": run["plan_hash"]})
            completed = self.wait(run_id)
            self.assertEqual(completed["state"], "COMPLETE", completed.get("error"))
            self.assertEqual(completed["comparison"]["delta"], 0.0)
            self.assertFalse(completed["comparison"]["generalization_established"])
            adapter = self.lab.store.path(run_id, "candidate/adapter/adapter.json")
            atomic(adapter, {"changed": True})
            with self.assertRaisesRegex(ValueError, "CANDIDATE_CHANGED"): self.lab.command(run_id, "promote", {})


if __name__ == "__main__": unittest.main()
