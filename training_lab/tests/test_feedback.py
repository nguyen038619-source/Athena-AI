"""CPU feedback contracts. Accepted judge reports below are explicit protocol fixtures."""
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from training_lab.feedback import FeedbackBridge
from athena_knowledge import KnowledgeRuntime
from codejudge import AnalysisRequest, SourceUnit, analyze
from codejudge.contracts import RunResult, TestResult
from codejudge.isolation import IsolationCapability, REQUIRED_GUARANTEES


def report_result(verdict="accepted", fixture=True, task_id="task-one"):
    code = "print(1)\n"
    source = SourceUnit("protocol-fixture.py", "python", hashlib.sha256(code.encode()).hexdigest(), "utf-8", code)
    report = analyze(AnalysisRequest(source))
    known = verdict not in {"inconclusive", "infrastructure_error"}
    report = replace(report, status="completed" if verdict == "accepted" else "failed" if known else "inconclusive",
                     test_results=(TestResult("fixture-test", RunResult(verdict, reason=None if known else "ISOLATION_UNAVAILABLE"), "tokens"),))
    return {"tasks": [{"task_id": task_id, "code": code, "report": report.to_dict(), "valid": known,
                       "passed": verdict == "accepted" if known else None}], "metrics": {"fixture": fixture}}


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name).resolve()
        self.bridge = FeedbackBridge(self.root)
        self.tasks = [{"id": "task-one", "family": "family-one", "skill_ids": ["python.boundary"],
                       "prompt": "MUST_NOT_BE_STORED_PROMPT", "problem": {"expected": "MUST_NOT_BE_STORED_EXPECTED"}}]

    def tearDown(self): self.temp.cleanup()

    def ticket(self, **changes):
        args = {"run_id": "run-one", "branch": "baseline", "model_id": "student-one", "checkpoint_id": "base-hash",
                "role": "student", "tasks": self.tasks, "mode": "synthetic"}
        args.update(changes)
        return self.bridge.precommit(**args)

    def test_forecasts_precede_outcomes_and_metadata_only(self):
        ticket = self.ticket(); receipt = self.bridge.ingest(ticket["ticket_id"], report_result())
        self.assertEqual(receipt["measured"], {"evaluated": 1, "valid": 1, "passing": 1, "correctness_rate": 1.0})
        self.assertTrue(receipt["replay_matches"])
        with KnowledgeRuntime(self.bridge.ledger) as runtime:
            events = runtime.events()
            forecast = next(r for r in events if r["kind"] == "expectation")
            outcome = next(r for r in events if r["kind"] == "evidence")
            self.assertLess(forecast["seq"], outcome["seq"])
            self.assertLess(forecast["payload"]["created_at"], outcome["payload"]["observed_at"])
            self.assertEqual(outcome["payload"]["expectation_id"], forecast["record_id"])
            self.assertEqual(outcome["payload"]["problem_family_id"], "family-one")
            self.assertFalse(outcome["payload"]["training_export_eligible"])
        text = json.dumps(ticket)+json.dumps(receipt)
        self.assertNotIn("MUST_NOT_BE_STORED", text)
        self.assertNotIn("print(1)", text)

    def test_precommit_and_ingest_are_idempotent(self):
        ticket = self.ticket(); duplicate = self.ticket()
        self.assertEqual(ticket["ticket_id"], duplicate["ticket_id"]); self.assertEqual(duplicate["status"], "duplicate")
        receipt = self.bridge.ingest(ticket["ticket_id"], report_result())
        with KnowledgeRuntime(self.bridge.ledger) as runtime: before = runtime.snapshot()
        again = self.bridge.ingest(ticket["ticket_id"], report_result())
        self.assertEqual(again["status"], "duplicate")
        with KnowledgeRuntime(self.bridge.ledger) as runtime:
            self.assertEqual(before, runtime.snapshot())
            self.assertEqual(len([r for r in runtime.events() if r["kind"] == "evidence"]), 1)
        self.assertEqual(receipt["profile"], again["profile"])

    def test_negative_observation_retained(self):
        ticket = self.ticket(); receipt = self.bridge.ingest(ticket["ticket_id"], report_result("wrong_answer"))
        self.assertEqual(receipt["measured"]["passing"], 0)
        with KnowledgeRuntime(self.bridge.ledger) as runtime:
            evidence = next(r["payload"] for r in runtime.events() if r["kind"] == "evidence")
            self.assertEqual(evidence["value"], 0); self.assertEqual(evidence["outcome_status"], "wrong_answer")

    def test_evaluator_fault_is_null_not_student_failure(self):
        ticket = self.ticket(mode="empirical")
        receipt = self.bridge.ingest(ticket["ticket_id"], report_result("inconclusive", fixture=False))
        self.assertEqual(receipt["measured"], {"evaluated": 1, "valid": 0, "passing": 0, "correctness_rate": None})
        self.assertEqual(receipt["profile"]["skills"][0]["effective_observations"], 0)

    def test_empirical_conclusive_claim_requires_isolation(self):
        ticket = self.ticket(mode="empirical"); results = report_result(fixture=False)
        for attestation in (None, {"available": False}, {"available": True, "runner": "none", "guarantees": []}):
            with self.assertRaisesRegex(ValueError, "ISOLATION_ATTESTATION"):
                self.bridge.ingest(ticket["ticket_id"], results, isolation=attestation)
        # Protocol capability fixture exercises validation; this is not an executed program.
        attestation = IsolationCapability(True, "protocol-fixture-only", "1", REQUIRED_GUARANTEES)
        receipt = self.bridge.ingest(ticket["ticket_id"], results, isolation=attestation)
        self.assertEqual(receipt["scope"]["mode"], "empirical")

    def test_modes_do_not_silently_mix(self):
        ticket = self.ticket()
        with self.assertRaisesRegex(ValueError, "MODE_MISMATCH"):
            self.bridge.ingest(ticket["ticket_id"], report_result(fixture=False))

    def test_protected_and_final_splits_refused_before_forecast(self):
        for split in ("protected_test", "final", "final_test", "test", "training"):
            with self.assertRaisesRegex(ValueError, "NONDEVELOPMENT"):
                self.ticket(tasks=[dict(self.tasks[0], split=split)])
        self.assertFalse(self.bridge.ledger.exists())

    def test_role_and_checkpoint_contexts_are_separate(self):
        student = self.ticket(); controller = self.ticket(role="controller", model_id="controller-one")
        self.bridge.ingest(student["ticket_id"], report_result())
        context = self.bridge.context(controller["ticket_id"])
        self.assertEqual(context["role"], "controller"); self.assertEqual(context["scope"]["subject_model_id"], "controller-one")
        self.assertEqual(context["profile"]["skills"][0]["effective_observations"], 0)
        candidate = self.ticket(branch="candidate", checkpoint_id="candidate-hash")
        self.assertNotEqual(student["scope"]["checkpoint_id"], candidate["scope"]["checkpoint_id"])

    def test_changed_source_missing_report_and_task_sets_refused(self):
        ticket = self.ticket(); changed = report_result(); changed["tasks"][0]["code"] = "print(2)\n"
        with self.assertRaisesRegex(ValueError, "SOURCE_HASH"): self.bridge.ingest(ticket["ticket_id"], changed)
        missing = report_result(); del missing["tasks"][0]["report"]
        with self.assertRaisesRegex(ValueError, "REPORT_REQUIRED"): self.bridge.ingest(ticket["ticket_id"], missing)
        with self.assertRaisesRegex(ValueError, "TASK_SET"): self.bridge.ingest(ticket["ticket_id"], report_result(task_id="other"))

    def test_forecast_cannot_be_backdated_after_result(self):
        ticket = self.ticket()
        with self.assertRaisesRegex(ValueError, "FORECAST_NOT_BEFORE"):
            self.bridge.ingest(ticket["ticket_id"], report_result(), observed_at="2020-01-01T00:00:00Z")

    def test_conflicting_result_replay_refused(self):
        ticket = self.ticket(); self.bridge.ingest(ticket["ticket_id"], report_result())
        with self.assertRaisesRegex(ValueError, "CONFLICTING_FEEDBACK_REPLAY"):
            self.bridge.ingest(ticket["ticket_id"], report_result("wrong_answer"))

    def test_interrupted_ingestion_recovers_without_double_count(self):
        tasks = self.tasks+[dict(self.tasks[0], id="task-two", family="family-two")]
        ticket = self.ticket(tasks=tasks); results = report_result()
        second = report_result(task_id="task-two")["tasks"][0]
        results["tasks"].append(second)
        actual = KnowledgeRuntime.ingest; calls = [0]
        def fail_second(runtime, evidence, **kwargs):
            calls[0] += 1
            if calls[0] == 2: raise RuntimeError("CONTROLLED_FAILURE")
            return actual(runtime, evidence, **kwargs)
        with patch.object(KnowledgeRuntime, "ingest", fail_second):
            with self.assertRaisesRegex(RuntimeError, "CONTROLLED_FAILURE"): self.bridge.ingest(ticket["ticket_id"], results)
        receipt = self.bridge.ingest(ticket["ticket_id"], results)
        self.assertEqual(len(receipt["evidence_ids"]), 2); self.assertTrue(receipt["replay_matches"])
        with KnowledgeRuntime(self.bridge.ledger) as runtime:
            self.assertEqual(len([r for r in runtime.events() if r["kind"] == "evidence"]), 2)

    def test_controller_experience_is_review_metadata_not_training(self):
        baseline = self.ticket(); candidate = self.ticket(branch="candidate", checkpoint_id="candidate-hash")
        self.bridge.ingest(baseline["ticket_id"], report_result("wrong_answer"))
        self.bridge.ingest(candidate["ticket_id"], report_result())
        args = {"run_id": "run-one", "controller_id": "controller-one", "baseline_ticket_id": baseline["ticket_id"],
                "candidate_ticket_id": candidate["ticket_id"], "plan_id": "plan-one"}
        experience = self.bridge.experience(**args)
        self.assertEqual(experience["observed_development_delta"], 1.0)
        self.assertFalse(experience["training_eligible"]); self.assertFalse(experience["causal_claim"])
        self.assertFalse(experience["neural_weight_update"])
        self.assertEqual(self.bridge.experience(**args)["status"], "duplicate")
        with self.assertRaisesRegex(ValueError, "CONTROLLER_MUST_BE_SEPARATE"):
            self.bridge.experience(**dict(args, controller_id="student-one"))


if __name__ == "__main__": unittest.main()
