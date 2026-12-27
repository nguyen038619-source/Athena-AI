"""Integrated revised flow. All protocol substitutes are labeled synthetic."""
import copy
from dataclasses import replace
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from training_lab.cli import fixture_init
from training_lab.contracts import digest, read, validate_plan
from training_lab.storage import atomic
from training_lab.supervisor import Supervisor


class ReconciledFlow(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name).resolve()
        fixture_init(self.root)
        self.lab = Supervisor(self.root/"state", self.root/"models", self.root/"data", self.root/"evaluation")
        self.lab.register(read(self.root/"register.json"))

    def tearDown(self): self.lab.close(); self.lab.store.db.close(); self.temp.cleanup()

    def wait(self, run_id):
        self.lab.threads[run_id].join(timeout=15)
        self.assertFalse(self.lab.threads[run_id].is_alive())
        return self.lab.status(run_id)

    def test_scaffold_research_is_real_orchestration_and_unverified_fixture(self):
        run_id = self.lab.create(read(self.root/"research-run.json"))["run_id"]
        self.lab.start(run_id); run = self.wait(run_id)
        self.assertEqual(run["state"], "AWAITING_APPROVAL", run.get("error"))
        research = run["research"]
        self.assertEqual(research["execution_origin"], "operator_provided")
        self.assertEqual(research["branches"]["branch_b"]["status"], "completed")
        self.assertEqual(research["branches"]["branch_a"]["status"], "completed")
        self.assertFalse(research["selection"]["two_branch_comparison"])
        self.assertIsNone(research["selection"]["preferred_candidate_id"])
        self.assertEqual(len(research["candidates"]), 2)
        kinds = [event["type"] for event in research["events"]]
        self.assertLess(kinds.index("candidate_proposed"), kinds.index("source_snapshot_validated"))
        self.assertIn("research_selection", run["plan"]["evidence_ids"])

    def test_research_hash_is_pinned(self):
        run_id = self.lab.create(read(self.root/"research-run.json"))["run_id"]
        changed = read(self.root/"data/owned-research.json"); changed["budget"]["max_seconds"] = 9
        atomic(self.root/"data/owned-research.json", changed)
        with self.assertRaisesRegex(ValueError, "RESEARCH_SNAPSHOT_CHANGED"): self.lab.preflight(run_id)

    def test_real_knowledge_skill_namespace_is_accepted(self):
        data = read(self.root/"data/owned.json")
        for row in data["records"]: row["skill_ids"] = ["algorithms.graph.traversal"]
        atomic(self.root/"data/owned.json", data)
        run_id = self.lab.create(read(self.root/"scaffold.json"))["run_id"]
        self.lab.start(run_id); run = self.wait(run_id)
        self.assertEqual(run["state"], "AWAITING_APPROVAL", run.get("error"))
        self.assertIn("algorithms.graph.traversal", run["plan"]["skill_ids"])

    def test_mandatory_inconclusive_judge_gate_remains_null(self):
        from codejudge.contracts import SourceUnit, AnalysisRequest, RunResult, TestResult
        from codejudge.orchestration import analyze
        from codejudge.isolation import IsolationCapability, REQUIRED_GUARANTEES
        from training_lab.worker import evaluate
        code = "pass\n"; source = SourceUnit("student.py", "python", hashlib.sha256(code.encode()).hexdigest(), "utf-8", code)
        report = replace(analyze(AnalysisRequest(source)), status="inconclusive",
                         test_results=(TestResult("finite-test", RunResult("accepted"), "tokens"),))
        run = self.lab.create(read(self.root/"fixture-run.json")); job = self.lab._job(run, "evaluate")
        capability = IsolationCapability(True, "protocol-fixture", "1", REQUIRED_GUARANTEES)
        with patch("training_lab.isolation.DockerRunner") as runner, patch("training_lab.worker.generator", return_value=lambda _:code), patch("codejudge.judging.judge", return_value=report):
            runner.return_value.probe.return_value = capability
            results = evaluate(job, lambda:True)
        self.assertFalse(results["tasks"][0]["valid"])
        self.assertIsNone(results["tasks"][0]["passed"])
        self.assertIsNone(results["metrics"]["pass_at_1"])

    def test_fixture_training_feedback_and_explicit_next_version(self):
        # The judge is a protocol fixture. Only adapter optimization/reload is real;
        # no independently executed coding-program benchmark is claimed by this test.
        from codejudge.contracts import SourceUnit, AnalysisRequest, RunResult, TestResult
        from codejudge.orchestration import analyze
        from codejudge.reporting import report_dict
        code = "print(0)\n"
        source = SourceUnit("fixture.py", "python", hashlib.sha256(code.encode()).hexdigest(), "utf-8", code)
        report = report_dict(replace(analyze(AnalysisRequest(source)), status="failed", test_results=(
            TestResult("empty", RunResult("wrong_answer"), "tokens"), TestResult("hello", RunResult("wrong_answer"), "tokens"))))
        run_id = self.lab.create(read(self.root/"fixture-run.json"))["run_id"]
        actual = self.lab._worker
        def worker(run_id, operation, **kwargs):
            if operation == "evaluate":
                return {"tasks": [{"task_id": "length_test", "valid": True, "passed": False,
                                   "code": code, "skill_ids": ["python_basics"], "report": report}],
                        "metrics": {"evaluated": 1, "valid": 1, "passing": 0, "pass_at_1": 0.0, "fixture": True}}
            return actual(run_id, operation, **kwargs)
        atomic(self.lab.store.path(run_id, "control.json"), {"action": "run"})
        with patch.object(self.lab, "preflight", return_value={"ready": True}), patch.object(self.lab, "_worker", side_effect=worker):
            self.lab.start(run_id); run = self.wait(run_id)
            self.assertEqual(run["state"], "AWAITING_APPROVAL", run.get("error"))
            self.assertIn("development_profile", run["plan"]["evidence_ids"])
            self.lab.approve(run_id, {"plan_id": run["plan"]["plan_id"], "plan_hash": run["plan_hash"]})
            run = self.wait(run_id)
        self.assertEqual(run["state"], "COMPLETE", run.get("error"))
        for branch in ("baseline", "candidate"):
            context = run["feedback"][branch]
            self.assertEqual(context["status"], "available")
            self.assertFalse(context["neural_weight_update"])
            self.assertEqual(sum(row["effective_observations"] for row in context["profile"]["skills"]), 1)
        self.assertFalse(run["feedback"]["controller_experience"]["training_eligible"])
        self.assertEqual(run["comparison"]["delta"], 0.0)
        self.lab.command(run_id, "promote", {})
        next_cfg = dict(read(self.root/"fixture-run.json"), model_id="candidate_"+run_id)
        next_run = self.lab.create(next_cfg)
        self.assertIsNotNone(next_run["manifest"]["model"]["starting_adapter"])
        self.assertEqual(next_run["manifest"]["model"]["lineage"], ["fixture-student", "candidate_"+run_id])
        self.assertEqual(self.lab._job(next_run, "evaluate")["starting_adapter_fingerprint"],
                         read(self.lab.store.path(run_id, "candidate/checkpoint_manifest.json"))["adapter_fingerprint"])
        manifest = next_run["manifest"]
        plan = dict(run["plan"], base_id=next_cfg["model_id"], hyperparameters=dict(run["plan"]["hyperparameters"], rank=2))
        with self.assertRaisesRegex(ValueError, "CONTINUATION_CONFIGURATION_MISMATCH"):
            validate_plan(plan, manifest, plan["evidence_ids"])


if __name__ == "__main__": unittest.main()
