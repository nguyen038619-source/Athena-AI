from dataclasses import asdict, replace
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO / "CodeJudge/src"))
sys.path.insert(0, str(REPO / "hardware_palace/python"))
from athena_knowledge import KnowledgeRuntime, Scope, Task
from athena_knowledge.integration import from_codejudge, hardware_reference, future_model_contract


class ActualIntegration(unittest.TestCase):
    def test_genuine_codejudge_static_is_not_student_acceptance(self):
        if not (REPO / "CodeJudge/src/codejudge").exists(): self.skipTest("CodeJudge absent: genuine integration unverified")
        environment = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(REPO / "CodeJudge/src")}
        result = subprocess.run([sys.executable, "-m", "codejudge", "analyze", str(REPO / "CodeJudge/examples/linear.py"), "--format", "json"],
                                env=environment, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0)
        report = json.loads(result.stdout)
        s = Scope("integration-no-model", "not-trained", "static-only", "codejudge-static-v1", "reference-b0-v1", mode="empirical")
        t = Task("genuine-static", ("algorithms.graph.traversal",), "genuine-static")
        e = from_codejudge(report, s, t, "static-attempt")
        self.assertIsNone(e.value)
        self.assertEqual(e.verification_status, "unknown")
        with tempfile.TemporaryDirectory() as directory, KnowledgeRuntime(Path(directory)/"state.sqlite3") as runtime:
            runtime.register_task_mapping(t); runtime.ingest(e)
            self.assertEqual(runtime.ingest(e)["status"], "duplicate")
            self.assertEqual(runtime.profile(s)["skills"][0]["effective_observations"], 0)
            self.assertTrue(runtime.replay()["matches_persisted"])

    def test_actual_hardware_reference_if_native_binary_exists(self):
        binary = REPO / "build/hardware_palace/athena-hardware"
        if not binary.exists(): self.skipTest("Hardware collector not built: genuine integration unverified")
        result = subprocess.run([str(binary), "scan", "--json"], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0)
        reference = hardware_reference(json.loads(result.stdout))
        self.assertFalse(reference["synthetic"])
        self.assertTrue(reference["hardware_snapshot_id"].startswith("snapshot-"))
        self.assertIn("not established", reference["collector_scope"])

    def test_schema_compatible_judge_fixture_aggregates_tests(self):
        from codejudge import AnalysisRequest, SourceUnit, analyze
        from codejudge.contracts import RunResult, TestResult
        from codejudge.reporting import report_dict
        text = "pass\n"
        report = analyze(AnalysisRequest(SourceUnit("trusted-fixture.py", "python", hashlib.sha256(text.encode()).hexdigest(), "utf-8", text)))
        # Explicit protocol fixture, not an executed candidate or a measured coding-model result.
        report = replace(report, test_results=tuple(TestResult(str(i), RunResult("accepted"), "tokens") for i in range(10)))
        s = Scope("fixture-adapter-only", "v0", "fixture", "fixture", "reference-b0-v1", mode="synthetic")
        task = Task("aggregate", ("algorithms.sorting",), "aggregate")
        e = from_codejudge(report_dict(report), s, task, "one", fixture=True)
        self.assertEqual(e.value, 1)
        with tempfile.TemporaryDirectory() as directory, KnowledgeRuntime(Path(directory)/"state.sqlite3") as runtime:
            runtime.register_task_mapping(task); runtime.ingest(e)
            row = next(r for r in runtime.profile(s)["skills"] if r["skill_id"] == "algorithms.sorting")
            self.assertEqual(row["effective_observations"], 1)

    def test_future_neural_operations_explicitly_unsupported(self):
        for operation in ("inference", "training", "weights", "deployment", "crawler"):
            self.assertEqual(future_model_contract(operation)["execution"], "none")


if __name__ == "__main__": unittest.main()
