"""Architecture reconciliation regressions; no external models or generated code run."""
import copy
from dataclasses import replace
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch
from training_lab.cli import fixture_init
from training_lab.comparison import compare
from training_lab.contracts import config, digest, read
from training_lab.storage import atomic
from training_lab.supervisor import Supervisor


def result(valid=True, passed=False):
    return {"tasks": [{"task_id": "task", "valid": valid, "passed": passed if valid else None, "code": "pass\n"}],
            "metrics": {"evaluated": 1, "valid": int(valid), "passing": int(passed and valid),
                        "pass_at_1": float(passed) if valid else None}}


class ComparisonAudit(unittest.TestCase):
    def test_equal_task_sets_required(self):
        for invalid in ({"tasks": [], "metrics": {}}, {"tasks": [dict(result()["tasks"][0], task_id="other")], "metrics": result()["metrics"]}):
            with self.assertRaisesRegex(ValueError, "PAIR_MISMATCH"): compare(result(), invalid, ["task"])

    def test_infrastructure_gap_is_not_improvement(self):
        report = compare(result(False), result(True, True), ["task"])
        self.assertFalse(report["comparable"]); self.assertIsNone(report["delta"])
        self.assertEqual(report["outcome"], "inconclusive")

    def test_denominators_and_types_checked(self):
        for key, value in (("valid", 2), ("passing", True), ("pass_at_1", float("nan"))):
            bad = result(); bad["metrics"][key] = value
            with self.assertRaisesRegex(ValueError, "DENOMINATOR"): compare(result(), bad, ["task"])

    def test_finite_observed_gain_not_generalization(self):
        report = compare(result(), result(True, True), ["task"])
        self.assertEqual(report["delta"], 1.0); self.assertFalse(report["generalization_established"])


class RegistryAudit(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name).resolve()
        fixture_init(self.root)
        self.lab = Supervisor(self.root/"state", self.root/"models", self.root/"data", self.root/"evaluation")
        self.lab.register(read(self.root/"register.json"))

    def tearDown(self): self.lab.close(); self.lab.store.db.close(); self.temp.cleanup()

    def test_objective_preserved_and_validated(self):
        cfg = dict(read(self.root/"scaffold.json"), objective="Improve boundary handling")
        self.assertEqual(self.lab.create(cfg)["manifest"]["config"]["objective"], cfg["objective"])
        for value in ("", "  ", [], "x"*2001):
            with self.assertRaisesRegex(ValueError, "OBJECTIVE"): config(dict(cfg, objective=value))

    def test_controller_role_alias_is_separate(self):
        record = dict(read(self.root/"register.json"), model_id="controller", role="controller")
        self.assertEqual(self.lab.register(record)["role"], "teacher")
        self.assertEqual(self.lab.capabilities()["controller"]["status"], "registered")
        with self.assertRaisesRegex(ValueError, "STUDENT_MODEL_REQUIRED"):
            self.lab.create(dict(read(self.root/"scaffold.json"), model_id="controller"))

    def test_candidate_without_promotion_remains_invalid(self):
        self.lab.store.register({"model_id": "promoted", "kind": "candidate", "role": "student"})
        with self.assertRaisesRegex(ValueError, "EXPLICIT_PROMOTION_REQUIRED"):
            self.lab.create(dict(read(self.root/"scaffold.json"), model_id="promoted"))

    def test_immutable_event_and_model_tables(self):
        run = self.lab.create(read(self.root/"scaffold.json"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.lab.store.db.execute("DELETE FROM events WHERE run=?", (run["run_id"],))
        self.lab.store.db.rollback()
        with self.assertRaises(sqlite3.IntegrityError):
            self.lab.store.db.execute("UPDATE models SET payload='{}'")
        self.lab.store.db.rollback()

    def test_inconclusive_candidate_cannot_promote(self):
        run_id = self.lab.create(read(self.root/"scaffold.json"))["run_id"]
        for phase in ("PREFLIGHT", "BASELINE_EVALUATION", "PROPOSAL", "AWAITING_APPROVAL", "DATA_PREPARATION", "TRAINING",
                      "CHECKPOINT_VALIDATION", "VALIDATION_EVALUATION", "COMPARISON", "COMPLETE"):
            self.lab.store.update(run_id, "test_fixture_transition", state=phase)
        self.lab.store.update(run_id, "test_fixture_result", comparison={"comparable": False})
        with self.assertRaisesRegex(ValueError, "CONCLUSIVE_EVALUATION_REQUIRED"): self.lab.command(run_id, "promote", {})

    def test_worker_refuses_changed_evaluation_before_loading_student(self):
        from training_lab.worker import evaluate
        job = {"evaluation": str(self.root/"evaluation/owned.json"), "evaluation_hash": "incorrect"}
        with patch("training_lab.isolation.DockerRunner") as runner, patch("training_lab.worker.generator") as generate:
            runner.return_value.probe.return_value.available = True
            with self.assertRaisesRegex(ValueError, "EVALUATION_CHANGED"): evaluate(job, lambda: True)
            generate.assert_not_called()

    def test_missing_impression_ledger_is_unavailable(self):
        from training_lab.integrations import KnowledgeBridge
        self.assertEqual(KnowledgeBridge(self.root/"missing.sqlite").impression("evidence")["status"], "not_available")

    def test_stale_approval_is_rejected_even_during_final_export(self):
        run_id = self.lab.create(read(self.root/"scaffold.json"))["run_id"]
        self.lab.start(run_id); self.lab.threads[run_id].join(timeout=10)
        run = self.lab.status(run_id)
        self.lab.active = run_id
        try:
            with self.assertRaisesRegex(ValueError, "STALE_APPROVAL"):
                self.lab.approve(run_id, {"plan_id": run["plan"]["plan_id"], "plan_hash": "outdated"})
        finally: self.lab.active = None


class CorrectnessFirstAudit(unittest.TestCase):
    def test_benchmark_does_not_execute_without_correctness(self):
        from codejudge import SourceUnit, AnalysisRequest, analyze
        from codejudge.benchmarking import benchmark
        from codejudge.isolation import IsolationCapability, REQUIRED_GUARANTEES
        from codejudge.judging import ProblemSpec, Fixture
        code = "print(1)\n"; source = SourceUnit("code.py", "python", hashlib.sha256(code.encode()).hexdigest(), "utf-8", code)
        report = analyze(AnalysisRequest(source))
        runner = Mock(); runner.capability.return_value = IsolationCapability(True, "protocol-fixture", "1", REQUIRED_GUARANTEES)
        response = benchmark(source, ProblemSpec("python", (Fixture("one", b"", b"1"),)), report, authorized=True, runner=runner)
        self.assertIn("CORRECTNESS_REQUIRED_BEFORE_BENCHMARK", response.limitations)
        runner.benchmark.assert_not_called()


if __name__ == "__main__": unittest.main()
