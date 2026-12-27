"""Evidence selection, not an optimizer or an authority to execute a proposal."""
from copy import deepcopy
import hashlib
import math
from .contracts import CandidatePlan, Requirement, text, ids
from ..contracts import VERSION, bounded, canonical, fields, identifier

CONCLUSIVE_FAILURES = {"wrong_answer", "compile_failure", "runtime_error", "timeout", "memory_limit", "output_limit"}
METRIC_UNITS = {"wall_time": "seconds", "cpu_time": "seconds", "peak_rss": "bytes"}


def _code_evidence(candidate, evidence, requirement):
    if evidence is None: return {"status": "uncertain", "reason": "INDEPENDENT_JUDGE_REPORT_UNAVAILABLE"}
    fields(evidence, ("report", "conditions"))
    from ..integrations import enable_local_modules
    enable_local_modules()
    from codejudge.reporting import validate_report
    report = validate_report(deepcopy(evidence["report"]))
    conditions = evidence["conditions"]
    fields(conditions, ("evaluation_hash", "hardware_snapshot_id", "runner_id", "fixture"))
    text(conditions["evaluation_hash"], 128); text(conditions["runner_id"], 128)
    if type(conditions["fixture"]) is not bool or conditions["fixture"] != requirement.fixture:
        raise ValueError("RESEARCH_FIXTURE_MODE_MISMATCH")
    if conditions["hardware_snapshot_id"] != requirement.hardware_snapshot_id: raise ValueError("JUDGE_HARDWARE_CONTEXT_MISMATCH")
    if (report["source_hash"] != hashlib.sha256(candidate.code.encode()).hexdigest() or report["language"] != candidate.language or
        report["policy_id"] != requirement.evaluation_protocol): raise ValueError("JUDGE_CANDIDATE_IDENTITY_MISMATCH")
    verdicts = [r["run"]["verdict"] for r in report["test_results"]]
    result = {"status": "uncertain", "reason": "CORRECTNESS_UNAVAILABLE", "report": report, "conditions": deepcopy(conditions)}
    if any(v in CONCLUSIVE_FAILURES for v in verdicts): result.update(status="rejected", reason="CORRECTNESS_FAILED")
    elif report["status"] == "completed" and verdicts and all(v == "accepted" for v in verdicts):
        result.update(status="accepted", reason="FINITE_CORRECTNESS_TESTS_PASSED")
    return result


def _training_evidence(candidate, evidence, requirement):
    if evidence is None: return {"status": "uncertain", "reason": "STUDENT_CHECKPOINT_RESULTS_REQUIRED"}
    fields(evidence, ("schema_version", "candidate_id", "requirement_id", "base_fingerprint", "data_access_id", "dataset_hash",
                      "evaluation_protocol", "task_ids", "outcomes", "adapter_class", "decoding_policy", "training_tokens",
                      "optimizer_steps", "elapsed_seconds", "peak_memory_bytes", "fixture"))
    if (evidence["schema_version"] != VERSION or evidence["candidate_id"] != candidate.candidate_id or
        evidence["requirement_id"] != requirement.requirement_id or evidence["evaluation_protocol"] != requirement.evaluation_protocol):
        raise ValueError("TRAINING_RESULT_IDENTITY_MISMATCH")
    for key in ("base_fingerprint", "data_access_id", "dataset_hash", "adapter_class"): text(evidence[key], 128)
    tasks = ids(evidence["task_ids"], required=True)
    outcomes = evidence["outcomes"]
    if not isinstance(outcomes, list) or len(outcomes) != len(tasks) or any(type(o) is not bool and o is not None for o in outcomes):
        raise ValueError("INVALID_TRAINING_OUTCOMES")
    if not isinstance(evidence["decoding_policy"], dict) or not evidence["decoding_policy"]: raise ValueError("DECODING_POLICY_REQUIRED")
    canonical(evidence["decoding_policy"])
    bounded(evidence["training_tokens"], 1, candidate.resource_budget["max_tokens"], True)
    bounded(evidence["optimizer_steps"], 1, candidate.resource_budget["max_steps"], True)
    bounded(evidence["elapsed_seconds"], 0, candidate.resource_budget["max_seconds"])
    if evidence["peak_memory_bytes"] is not None: bounded(evidence["peak_memory_bytes"], 0, candidate.resource_budget["max_memory_bytes"], True)
    if type(evidence["fixture"]) is not bool or evidence["fixture"] != requirement.fixture: raise ValueError("RESEARCH_FIXTURE_MODE_MISMATCH")
    valid = [o for o in outcomes if o is not None]
    return {"status": "accepted" if len(valid) == len(tasks) else "uncertain", "reason": "MATCHED_STUDENT_RESULTS_TO_BE_CHECKED" if len(valid) == len(tasks) else "STUDENT_EVALUATION_INCOMPLETE",
            "result": deepcopy(evidence), "success_fraction": sum(valid)/len(valid) if valid else None,
            "valid_tasks": len(valid), "evaluated_tasks": len(tasks)}


def _code_comparison(left, right):
    a, b = left["evidence"], right["evidence"]
    ra, rb = a["report"], b["report"]
    checkers = lambda report: [(r["id"], r["checker"]) for r in report["test_results"]]
    if (a["conditions"] != b["conditions"] or canonical(ra["environment"]) != canonical(rb["environment"]) or
        canonical(ra["tool_versions"]) != canonical(rb["tool_versions"]) or checkers(ra) != checkers(rb)):
        return {"status": "incomparable", "reason": "BENCHMARK_CONDITIONS_DIFFER", "metrics": []}
    metrics = []
    for name, unit in METRIC_UNITS.items():
        ma = [m for m in ra["performance"] if m["name"] == name and m["status"] in {"measured", "empirical"}]
        mb = [m for m in rb["performance"] if m["name"] == name and m["status"] in {"measured", "empirical"}]
        if len(ma) > 1 or len(mb) > 1: raise ValueError("DUPLICATE_PERFORMANCE_METRIC")
        if not ma or not mb: continue
        x, y = ma[0], mb[0]
        if any(type(m["value"]) not in {int, float} or not math.isfinite(m["value"]) or m["value"] < 0 for m in (x, y)):
            return {"status": "incomparable", "reason": "METRIC_MEASUREMENT_INVALID", "metrics": []}
        if x["unit"] != unit or y["unit"] != unit or x["method"] != y["method"] or x["status"] != y["status"]:
            return {"status": "incomparable", "reason": "METRIC_UNITS_OR_METHOD_DIFFER", "metrics": []}
        metrics.append({"name": name, "unit": unit, "method": x["method"], "status": x["status"],
                        "left": x["value"], "right": y["value"], "lower_is_better": True})
    return {"status": "comparable" if metrics else "uncertain", "reason": "MATCHED_MEASURED_METRICS" if metrics else "PERFORMANCE_METRICS_UNAVAILABLE", "metrics": metrics}


def _training_comparison(left, right):
    a, b = left["evidence"]["result"], right["evidence"]["result"]
    matched = ("base_fingerprint", "data_access_id", "evaluation_protocol", "task_ids", "adapter_class", "decoding_policy", "training_tokens", "optimizer_steps", "fixture")
    differences = [k for k in matched if canonical(a[k]) != canonical(b[k])]
    disclosed = {k: {"left": a[k], "right": b[k]} for k in ("dataset_hash", "elapsed_seconds", "peak_memory_bytes") if a[k] != b[k]}
    if differences: return {"status": "incomparable", "reason": "STUDENT_CONDITIONS_OR_BUDGET_DIFFER", "differences": differences, "disclosed_differences": disclosed, "metrics": []}
    return {"status": "comparable", "reason": "MATCHED_STUDENT_CHECKPOINT_RESULTS", "disclosed_differences": disclosed,
            "metrics": [{"name": "success_fraction", "unit": "fraction", "status": "measured", "method": "paired-finite-tasks",
                         "left": left["evidence"]["success_fraction"], "right": right["evidence"]["success_fraction"],
                         "denominator": len(a["task_ids"]), "lower_is_better": False}]}


def select_candidates(requirement, candidates, *, codejudge_reports=None, training_results=None):
    """Keep all outcomes and select only from actual matching independent evidence."""
    requirement = Requirement.from_dict(requirement.to_dict() if isinstance(requirement, Requirement) else requirement)
    codejudge_reports, training_results = codejudge_reports or {}, training_results or {}
    parsed = [CandidatePlan.from_dict(c.to_dict() if isinstance(c, CandidatePlan) else c, requirement) for c in candidates]
    if len(parsed) > 2 or len({c.candidate_id for c in parsed}) != len(parsed): raise ValueError("INVALID_CANDIDATE_SET")
    rows = []
    for candidate in parsed:
        try:
            evidence = (_code_evidence(candidate, codejudge_reports.get(candidate.candidate_id), requirement)
                        if candidate.intervention_type == "software_optimization" else
                        _training_evidence(candidate, training_results.get(candidate.candidate_id), requirement))
        except (ValueError, KeyError, TypeError) as error:
            reason = str(error) if isinstance(error, ValueError) and str(error).isupper() else "INVALID_VERIFICATION_EVIDENCE"
            evidence = {"status": "uncertain", "reason": reason}
        rows.append({"candidate_id": candidate.candidate_id, "origin": candidate.origin, "intervention_type": candidate.intervention_type,
                     "status": evidence["status"], "reason": evidence["reason"], "evidence": evidence})
    accepted = [r for r in rows if r["status"] == "accepted"]
    comparison = {"status": "unavailable", "reason": "TWO_USABLE_BRANCH_CANDIDATES_REQUIRED", "metrics": []}
    if len(accepted) == 2:
        if accepted[0]["origin"] == accepted[1]["origin"] or accepted[0]["intervention_type"] != accepted[1]["intervention_type"]:
            comparison = {"status": "incomparable", "reason": "CANDIDATE_ORIGINS_OR_INTERVENTIONS_DIFFER", "metrics": []}
        else:
            try:
                comparison = (_code_comparison if accepted[0]["intervention_type"] == "software_optimization" else _training_comparison)(*accepted)
            except (ValueError, KeyError, TypeError) as error:
                reason = str(error) if isinstance(error, ValueError) and str(error).isupper() else "INVALID_COMPARISON_EVIDENCE"
                comparison = {"status": "incomparable", "reason": reason, "metrics": []}
    preferred = None
    if comparison["status"] == "comparable":
        signs = [(-1 if m["left"] < m["right"] else 1 if m["left"] > m["right"] else 0) * (1 if m["lower_is_better"] else -1) for m in comparison["metrics"]]
        if any(s < 0 for s in signs) and not any(s > 0 for s in signs): preferred = accepted[0]["candidate_id"]
        elif any(s > 0 for s in signs) and not any(s < 0 for s in signs): preferred = accepted[1]["candidate_id"]
        comparison["trade_off"] = any(s < 0 for s in signs) and any(s > 0 for s in signs)
    return {"schema_version": VERSION, "requirement_id": requirement.requirement_id, "candidates": rows,
            "two_branch_comparison": comparison["status"] == "comparable", "comparison": comparison,
            "preferred_candidate_id": preferred, "selection_requires_operator_approval": True, "fixture": requirement.fixture,
            "limitations": ["Finite tests do not prove universal correctness; measured efficiency is not neural improvement.",
                            "Proposal approval and trusted execution remain outside this selection function.",
                            "Fixture reports test contracts only; they do not establish real benchmark results."]}
