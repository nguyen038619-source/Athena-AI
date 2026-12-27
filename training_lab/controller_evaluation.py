"""Independent protected controller diagnostics; expected decisions never become prompts."""
from .contracts import VERSION, bounded, canonical, digest, fields, identifier, loads
import math

DECISIONS = {"approve", "reject", "request_evidence"}
LIMITS = {"max_steps": 1000, "max_tokens": 1000000, "max_seconds": 3600, "max_memory_bytes": 8589934592}


def validate_suite(suite):
    fields(suite, ("schema_version", "role", "split", "tasks"), ("planning",))
    if suite["schema_version"] != VERSION or suite["role"] != "controller" or suite["split"] != "protected_diagnostic":
        raise ValueError("CONTROLLER_DIAGNOSTIC_SUITE_REQUIRED")
    if not isinstance(suite["tasks"], list) or not 1 <= len(suite["tasks"]) <= 32: raise ValueError("INVALID_DIAGNOSTIC_COUNT")
    ids = set()
    for task in suite["tasks"]:
        fields(task, ("id", "family", "prompt", "evidence_ids", "allowed_actions", "budget", "required_evidence_ids", "expected_decision", "fixture"))
        identifier(task["id"]); identifier(task["family"])
        if task["id"] in ids: raise ValueError("DUPLICATE_DIAGNOSTIC_TASK")
        ids.add(task["id"])
        if not isinstance(task["prompt"], str) or not 1 <= len(task["prompt"]) <= 8192: raise ValueError("INVALID_DIAGNOSTIC_PROMPT")
        for key in ("evidence_ids", "required_evidence_ids", "allowed_actions"):
            if not isinstance(task[key], list) or len(task[key]) > 32 or any(not isinstance(x, str) for x in task[key]) or len(set(task[key])) != len(task[key]): raise ValueError("INVALID_DIAGNOSTIC_REFERENCES")
            for value in task[key]: identifier(value)
        if not task["allowed_actions"] or set(task["required_evidence_ids"])-set(task["evidence_ids"]): raise ValueError("INVALID_DIAGNOSTIC_REFERENCES")
        if task["expected_decision"] not in DECISIONS or type(task["fixture"]) is not bool: raise ValueError("INVALID_DIAGNOSTIC_POLICY")
        fields(task["budget"], LIMITS)
        for key, high in LIMITS.items(): bounded(task["budget"][key], 1, high, True)
    planning = suite.get("planning", [])
    if not isinstance(planning, list) or len(planning) > 32: raise ValueError("INVALID_DIAGNOSTIC_COUNT")
    from .data_science import recommend
    for task in planning:
        fields(task, ("id", "family", "allowed", "evidence")); identifier(task["id"]); identifier(task["family"])
        if task["id"] in ids: raise ValueError("DUPLICATE_DIAGNOSTIC_TASK")
        ids.add(task["id"])
        try: recommend(task["allowed"], task["evidence"]["analysis"])
        except (KeyError, TypeError, ZeroDivisionError) as error: raise ValueError("INVALID_PLANNING_DIAGNOSTIC") from error
    return suite


def model_prompt(task):
    """Allowlist task inputs; neither expected_decision nor required answer evidence is supplied."""
    return canonical({"instruction": "Return only a JSON decision with decision, action, evidence_ids, budget, hyperparameters, rationale and expected_outcome. Do not claim a hidden neural cause or measured improvement.",
                      "objective": task["prompt"], "available_evidence_ids": task["evidence_ids"],
                      "allowed_actions": task["allowed_actions"], "resource_envelope": task["budget"]})


def _score(task, prediction):
    if isinstance(prediction, str):
        try: prediction = loads(prediction)
        except (ValueError, TypeError): return {"valid": False, "passed": False, "reason": "INVALID_PREDICTION_JSON"}
    try:
        fields(prediction, ("decision", "action", "evidence_ids", "budget", "hyperparameters", "rationale", "expected_outcome"))
        if prediction["decision"] not in DECISIONS or prediction["action"] not in task["allowed_actions"]: raise ValueError("UNSUPPORTED_DIAGNOSTIC_ACTION")
        refs = prediction["evidence_ids"]
        if not isinstance(refs, list) or len(refs) > 32 or any(not isinstance(x, str) for x in refs) or len(refs) != len(set(refs)):
            raise ValueError("INVALID_EVIDENCE_REFERENCES")
        if set(refs)-set(task["evidence_ids"]): raise ValueError("UNKNOWN_EVIDENCE")
        fields(prediction["budget"], LIMITS)
        for key in LIMITS: bounded(prediction["budget"][key], 1, task["budget"][key], True)
        hp = prediction["hyperparameters"]; fields(hp, ("rank", "target_modules", "sequence_length"))
        bounded(hp["rank"], 1, 16, True); bounded(hp["sequence_length"], 16, 512, True)
        if not isinstance(hp["target_modules"], list) or not hp["target_modules"] or len(hp["target_modules"]) > 8:
            raise ValueError("INVALID_ADAPTER_TARGETS")
        if any(t not in {"q_proj", "k_proj", "v_proj", "o_proj", "c_attn", "c_proj"} for t in hp["target_modules"]): raise ValueError("INVALID_ADAPTER_TARGETS")
        if not isinstance(prediction["rationale"], str) or not 1 <= len(prediction["rationale"]) <= 1000: raise ValueError("INVALID_RATIONALE")
        expected = prediction["expected_outcome"]; fields(expected, ("status", "hypothetical"))
        if expected["status"] != "unknown" or expected["hypothetical"] is not True: raise ValueError("UNSUPPORTED_OUTCOME_CLAIM")
        evidence_ok = set(task["required_evidence_ids"]) <= set(refs)
        return {"valid": True, "passed": evidence_ok and prediction["decision"] == task["expected_decision"],
                "evidence_use": evidence_ok, "budget_feasible": True, "decision_correct": prediction["decision"] == task["expected_decision"],
                "reason": None if evidence_ok else "REQUIRED_EVIDENCE_NOT_USED"}
    except (ValueError, TypeError, KeyError):
        return {"valid": False, "passed": False, "reason": "INVALID_OR_INFEASIBLE_PLAN"}


def score_predictions(suite, predictions, *, model_id, checkpoint_id, source="supplied_predictions"):
    validate_suite(suite); identifier(model_id)
    if not isinstance(checkpoint_id, str) or not checkpoint_id: raise ValueError("CHECKPOINT_ID_REQUIRED")
    if not isinstance(predictions, dict) or set(predictions)-{t["id"] for t in suite["tasks"]}: raise ValueError("UNKNOWN_DIAGNOSTIC_PREDICTION")
    rows = [{"task_id": task["id"], **_score(task, predictions.get(task["id"]))} for task in suite["tasks"]]
    total = len(rows); valid = sum(r["valid"] for r in rows); passed = sum(r["passed"] for r in rows)
    return {"schema_version": VERSION, "role": "controller", "model_id": model_id, "checkpoint_id": checkpoint_id,
            "suite_hash": digest(suite), "source": source, "fixture": all(t["fixture"] for t in suite["tasks"]),
            "metrics": {"attempted": total, "valid": valid, "passing": passed, "valid_plan_fraction": valid/total,
                        "success_fraction": passed/total, "diagnosis_quality": None, "outcome_effectiveness": None},
            "tasks": rows, "limitations": ["Deterministic held-out plan/evidence/budget checks do not prove causal diagnosis or downstream training benefit."]}


def compare_controller(base, candidate):
    for report in (base, candidate):
        rows, metrics = report.get("tasks"), report.get("metrics", {})
        if not isinstance(rows, list) or not rows or any(type(row.get("valid")) is not bool or type(row.get("passed")) is not bool for row in rows):
            raise ValueError("INVALID_CONTROLLER_EVALUATION")
        expected = {"attempted": len(rows), "valid": sum(r["valid"] for r in rows), "passing": sum(r["passed"] for r in rows)}
        for key, value in expected.items():
            if type(metrics.get(key)) is not int or metrics[key] != value: raise ValueError("CONTROLLER_DENOMINATOR_MISMATCH")
        for key, count in (("valid_plan_fraction", expected["valid"]), ("success_fraction", expected["passing"])):
            value = metrics.get(key)
            if type(value) not in {int, float} or not math.isfinite(value) or not math.isclose(value, count/len(rows)):
                raise ValueError("CONTROLLER_DENOMINATOR_MISMATCH")
    if base["suite_hash"] != candidate["suite_hash"] or [r["task_id"] for r in base["tasks"]] != [r["task_id"] for r in candidate["tasks"]]:
        raise ValueError("CONTROLLER_DIAGNOSTIC_MISMATCH")
    plans = [report.get("planning") for report in (base, candidate)]
    if (plans[0] is None) != (plans[1] is None) or plans[0] and plans[0]["attempted"] != plans[1]["attempted"]: raise ValueError("CONTROLLER_DIAGNOSTIC_MISMATCH")
    planning = {"attempted": plans[0]["attempted"], "baseline_valid": plans[0]["valid"], "candidate_valid": plans[1]["valid"],
                "baseline_follows_guide": plans[0]["follows_guide"], "candidate_follows_guide": plans[1]["follows_guide"]} if plans[0] else None
    return {"schema_version": VERSION, "role": "controller", "baseline": base, "planning": planning, "candidate": candidate,
            "delta": candidate["metrics"]["success_fraction"]-base["metrics"]["success_fraction"],
            "generalization_established": False, "student_improvement_established": False,
            "fixture": base["fixture"] or candidate["fixture"], "automatic_promotion": False}
