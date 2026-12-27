"""Protocol fixtures only: no crawler, generated program or real benchmark runs."""
from copy import deepcopy
from dataclasses import replace
import hashlib
import threading
import unittest
from unittest.mock import Mock
from training_lab import integrations
from training_lab.research import (CandidatePlan, ExternalBranch, OwnedSourceProvider, Requirement,
                                   ResearchBudget, run_research, select_candidates)


def requirement():
    return {"schema_version": "1.0.0", "requirement_id": "boundary-research", "objective": "Investigate boundary handling",
            "skill_ids": ["algorithms.graph.traversal"], "evidence_ids": ["baseline-observation"],
            "baseline_artifact": "base-v1", "evaluation_protocol": "research-fixture-v1", "hardware_snapshot_id": None, "fixture": True}


def source():
    return {"source_id": "owned-source", "repository": "owner/owned-fixtures", "revision": "owned-fixture-v1", "path": "examples/owned.py",
            "license": "owned", "attribution": "ATHENA owned protocol fixture", "approved": True, "training_eligible": True,
            "code": "print(0)\n", "fixture": True}


def candidate(origin="independent_engineering", ident="independent", kind="software_optimization"):
    external = origin == "external_research"
    record = source()
    return {"schema_version": "1.0.0", "candidate_id": ident, "origin": origin, "intervention_type": kind,
            "requirement_id": "boundary-research", "evidence_ids": ["baseline-observation"],
            "source_ids": ["owned-source"] if external else [], "license": "owned",
            "provenance": [{k: record[k] for k in ("source_id", "revision", "license", "attribution")}] if external else [],
            "baseline_artifact": "base-v1", "language": "python" if kind == "software_optimization" else None,
            "code": "print(1)\n" if kind == "software_optimization" else None,
            "configuration": {} if kind == "software_optimization" else {"steps": 2, "learning_rate": .001},
            "expected_outcome": "Unknown until independent evaluation.", "resource_budget": ResearchBudget().to_dict(),
            "verification_status": "pending", "fixture": True}


def judge_evidence(c, verdict="accepted", seconds=1.0, unit="seconds", evaluation_hash="a"*64):
    from codejudge import AnalysisRequest, SourceUnit, analyze
    from codejudge.contracts import Policy, TestResult, RunResult, Metric
    code = c["code"]
    s = SourceUnit("protocol-only.py", "python", hashlib.sha256(code.encode()).hexdigest(), "utf-8", code)
    report = analyze(AnalysisRequest(s, Policy(id="research-fixture-v1")))
    report = replace(report, status="completed" if verdict == "accepted" else "failed",
                     test_results=(TestResult("owned-test", RunResult(verdict), "tokens"),),
                     performance=(Metric("wall_time", seconds, unit, "protocol-fixture-only", "measured"),))
    return {"report": report.to_dict(), "conditions": {"evaluation_hash": evaluation_hash, "hardware_snapshot_id": None,
            "runner_id": "protocol-fixture-not-executed", "fixture": True}}


def training_evidence(c, outcomes=None):
    return {"schema_version": "1.0.0", "candidate_id": c["candidate_id"], "requirement_id": c["requirement_id"],
            "base_fingerprint": "base-fixture", "data_access_id": "approved-pool", "dataset_hash": "dataset-fixture",
            "evaluation_protocol": "research-fixture-v1", "task_ids": ["first", "second"], "outcomes": outcomes or [False, True],
            "adapter_class": "fixture-low-rank", "decoding_policy": {"do_sample": False}, "training_tokens": 8,
            "optimizer_steps": 2, "elapsed_seconds": 1.0, "peak_memory_bytes": None, "fixture": True}


class ResearchContracts(unittest.TestCase):
    def test_requirement_preserves_existing_taxonomy(self):
        self.assertEqual(Requirement.from_dict(requirement()).skill_ids, ("algorithms.graph.traversal",))
        with self.assertRaises(ValueError): Requirement.from_dict(dict(requirement(), skill_ids=["../escape"]))

    def test_unknown_fields_and_unsupported_changes_rejected(self):
        for change in ({"shell": "arbitrary"}, {"intervention_type": "architecture_experiment"}, {"verification_status": "accepted"},
                       {"evidence_ids": ["missing"]}, {"fixture": False}, {"baseline_artifact": "other"}):
            with self.assertRaises(ValueError): CandidatePlan.from_dict(dict(candidate(), **change), requirement())

    def test_no_unbounded_or_nonfinite_budget(self):
        for change in ({"max_seconds": float("nan")}, {"max_candidates": 3}, {"max_steps": True}):
            with self.assertRaises(ValueError): ResearchBudget.from_dict(change)

    def test_multibyte_candidate_code_obeys_byte_budget(self):
        c = candidate(); c["code"] = "α"*100; c["resource_budget"]["max_source_bytes"] = 128
        with self.assertRaisesRegex(ValueError, "SOURCE_BUDGET"): CandidatePlan.from_dict(c, requirement())

    def test_training_proposal_cannot_supply_executable_code(self):
        c = candidate(kind="training_strategy"); c["code"] = "print(1)"
        with self.assertRaisesRegex(ValueError, "TRAINING_CODE_EXECUTION_REFUSED"): CandidatePlan.from_dict(c, requirement())

    def test_independent_candidate_cannot_claim_external_provenance(self):
        c = candidate(); c["source_ids"] = ["owned-source"]
        with self.assertRaisesRegex(ValueError, "CONTAMINATION"): CandidatePlan.from_dict(c, requirement())


class SourceContracts(unittest.TestCase):
    def test_provenance_and_original_code_preserved(self):
        row = source(); provider = OwnedSourceProvider([row])
        acquired = provider.acquire(requirement(), {})
        self.assertEqual(acquired[0]["code"], row["code"])
        self.assertEqual(acquired[0]["content_hash"], hashlib.sha256(row["code"].encode()).hexdigest())
        row["code"] = "changed"
        self.assertNotEqual(provider.acquire(requirement(), {})[0]["code"], "changed")

    def test_ineligible_unknown_license_paths_and_secrets_refused(self):
        for change in ({"license": "unknown"}, {"approved": False}, {"training_eligible": False}, {"path": "../secret"},
                       {"path": ".env"}, {"path": "C:\\secret"}, {"code": "api_key='abcdefghijklmnop'"}, {"fixture": False}):
            with self.assertRaises(ValueError): OwnedSourceProvider([dict(source(), **change)]).acquire(requirement(), {})

    def test_source_bytes_and_duplicates_bounded(self):
        with self.assertRaisesRegex(ValueError, "BUDGET"): OwnedSourceProvider([source()]).acquire(requirement(), {"max_source_bytes": 2})
        with self.assertRaisesRegex(ValueError, "DUPLICATE"): OwnedSourceProvider([source(), source()]).acquire(requirement(), {})


class BranchIndependence(unittest.TestCase):
    def test_independent_branch_finishes_before_source_acquisition(self):
        order = []; contexts = []
        class Provider(OwnedSourceProvider):
            def acquire(self, req, budget): order.append("source-acquired"); return super().acquire(req, budget)
        def independent(context):
            order.append("independent-finished"); contexts.append(deepcopy(context)); context["requirement"]["objective"] = "mutated"
            return candidate()
        def external(context):
            order.append("external-proposed"); self.assertEqual(context["sources"][0]["code"], source()["code"])
            self.assertEqual(context["requirement"]["objective"], requirement()["objective"])
            return candidate("external_research", "external")
        report = run_research(requirement(), {}, independent=independent, external=ExternalBranch(Provider([source()]), external))
        self.assertEqual(order, ["independent-finished", "source-acquired", "external-proposed"])
        self.assertNotIn("sources", contexts[0]); self.assertNotIn("candidate", contexts[0])
        self.assertEqual(len(report["candidates"]), 2)
        self.assertEqual(report["sources"][0]["code"], source()["code"])
        self.assertFalse(report["selection"]["two_branch_comparison"])

    def test_missing_crawler_is_unavailable_not_synthetic_success(self):
        report = run_research(requirement(), {}, independent=lambda context: candidate())
        self.assertEqual(report["branches"]["branch_a"]["status"], "unavailable")
        self.assertFalse(report["selection"]["two_branch_comparison"])

    def test_mismatched_provenance_invalidates_external_candidate(self):
        invalid = candidate("external_research", "external"); invalid["provenance"][0]["revision"] = "invented"
        report = run_research(requirement(), {}, independent=None, external=ExternalBranch(OwnedSourceProvider([source()]), lambda context: invalid))
        self.assertEqual(report["branches"]["branch_a"]["status"], "failed")
        self.assertEqual(report["candidates"], [])

    def test_cancellation_never_calls_a_proposer(self):
        event = threading.Event(); event.set(); propose = Mock()
        report = run_research(requirement(), {}, independent=propose, cancel=event)
        self.assertEqual(report["status"], "cancelled"); propose.assert_not_called()

    def test_expired_callback_is_not_accepted(self):
        timer = [0.0]
        def propose(context): timer[0] = 3.0; return candidate()
        report = run_research(requirement(), {"max_seconds": 1}, independent=propose, clock=lambda: timer[0])
        self.assertEqual(report["status"], "budget_exceeded"); self.assertEqual(report["candidates"], [])

    def test_callback_error_does_not_leak_raw_message(self):
        def propose(context): raise RuntimeError("private credential should never be logged")
        report = run_research(requirement(), {}, independent=propose)
        self.assertEqual(report["branches"]["branch_b"]["reason"], "RESEARCH_PROPOSER_FAILED")
        self.assertNotIn("private credential", str(report))

    def test_candidate_cap_checked_before_running_another_proposer(self):
        budget = ResearchBudget.from_dict({"max_candidates": 1}).to_dict()
        c = candidate(); c["resource_budget"] = budget
        external = Mock()
        report = run_research(requirement(), budget, independent=lambda context: c,
                              external=ExternalBranch(OwnedSourceProvider([source()]), external))
        external.assert_not_called()
        self.assertEqual(report["branches"]["branch_a"]["status"], "budget_exceeded")


class CorrectnessFirstSelection(unittest.TestCase):
    def setUp(self): self.a, self.b = candidate("external_research", "external"), candidate()

    def select(self, a=None, b=None):
        return select_candidates(requirement(), [self.a, self.b], codejudge_reports={"external": a or judge_evidence(self.a),
                                                                                 "independent": b or judge_evidence(self.b)})

    def test_faster_incorrect_program_rejected(self):
        report = self.select(judge_evidence(self.a, "wrong_answer", .001), judge_evidence(self.b, seconds=20))
        self.assertEqual(report["candidates"][0]["status"], "rejected")
        self.assertIsNone(report["preferred_candidate_id"]); self.assertFalse(report["two_branch_comparison"])

    def test_units_and_conditions_must_match(self):
        for other in (judge_evidence(self.b, unit="milliseconds"), judge_evidence(self.b, evaluation_hash="b"*64)):
            report = self.select(b=other)
            self.assertEqual(report["comparison"]["status"], "incomparable")
            self.assertIsNone(report["preferred_candidate_id"])

    def test_known_measured_efficiency_is_explicitly_scoped(self):
        report = self.select(judge_evidence(self.a, seconds=2), judge_evidence(self.b, seconds=1))
        self.assertEqual(report["preferred_candidate_id"], "independent")
        self.assertTrue(report["fixture"]); self.assertTrue(report["selection_requires_operator_approval"])

    def test_static_analysis_never_substitutes_for_correctness(self):
        static = judge_evidence(self.a); static["report"]["test_results"] = []
        self.assertEqual(self.select(a=static)["candidates"][0]["status"], "uncertain")

    def test_wrong_source_report_is_uncertain(self):
        wrong = judge_evidence(self.a); wrong["report"]["source_hash"] = "0"*64
        self.assertEqual(self.select(a=wrong)["candidates"][0]["reason"], "JUDGE_CANDIDATE_IDENTITY_MISMATCH")

    def test_invalid_or_missing_measurements_never_produce_a_preference(self):
        for value in (None, float("nan"), float("inf"), -1, True, "1"):
            evidence = judge_evidence(self.a)
            evidence["report"]["performance"][0]["value"] = value
            report = self.select(a=evidence)
            self.assertEqual(report["candidates"][0]["status"], "uncertain")
            self.assertIsNone(report["preferred_candidate_id"])
        a, b = judge_evidence(self.a), judge_evidence(self.b)
        a["report"]["performance"] = []; b["report"]["performance"] = []
        report = self.select(a, b)
        self.assertEqual(report["comparison"]["status"], "uncertain")
        self.assertIsNone(report["preferred_candidate_id"])

    def test_complexity_unknown_is_preserved_without_new_claims(self):
        evidence = judge_evidence(self.a); claims = deepcopy(evidence["report"]["complexity_claims"])
        report = self.select(a=evidence)
        self.assertEqual(report["candidates"][0]["evidence"]["report"]["complexity_claims"], claims)

    def test_training_strategy_ignores_code_timing_without_student_results(self):
        a = candidate("external_research", "external", "training_strategy"); b = candidate(kind="training_strategy")
        report = select_candidates(requirement(), [a, b], codejudge_reports={"external": judge_evidence(self.a)})
        self.assertTrue(all(r["status"] == "uncertain" for r in report["candidates"]))
        self.assertFalse(report["two_branch_comparison"])

    def test_training_results_require_matched_compute_and_task_conditions(self):
        a = candidate("external_research", "external", "training_strategy"); b = candidate(kind="training_strategy")
        before, after = training_evidence(a), training_evidence(b, [True, True])
        report = select_candidates(requirement(), [a, b], training_results={"external": before, "independent": after})
        self.assertEqual(report["preferred_candidate_id"], "independent")
        after["training_tokens"] = 9
        report = select_candidates(requirement(), [a, b], training_results={"external": before, "independent": after})
        self.assertEqual(report["comparison"]["status"], "incomparable")

    def test_incomplete_student_results_never_win(self):
        a = candidate("external_research", "external", "training_strategy"); b = candidate(kind="training_strategy")
        report = select_candidates(requirement(), [a, b], training_results={"external": training_evidence(a, [None, True]), "independent": training_evidence(b)})
        self.assertIsNone(report["preferred_candidate_id"])
        self.assertEqual(report["candidates"][0]["status"], "uncertain")


if __name__ == "__main__": unittest.main()
