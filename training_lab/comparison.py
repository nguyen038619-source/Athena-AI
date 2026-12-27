"""Paired correctness comparison; missing infrastructure never becomes a gain."""
import math


def validate_results(results, expected_ids):
    tasks = results.get("tasks")
    if not isinstance(tasks, list) or not tasks or [r.get("task_id") for r in tasks] != expected_ids:
        raise ValueError("EVALUATION_PAIR_MISMATCH")
    if len(set(expected_ids)) != len(expected_ids): raise ValueError("DUPLICATE_EVALUATION_TASK")
    valid = []
    for row in tasks:
        if type(row.get("valid")) is not bool or not isinstance(row.get("code"), str): raise ValueError("INVALID_EVALUATION_RESULT")
        if row["valid"]:
            if type(row.get("passed")) is not bool: raise ValueError("INVALID_EVALUATION_RESULT")
            valid.append(row)
        elif row.get("passed") is not None: raise ValueError("INVALID_EVALUATION_RESULT")
    metrics = results.get("metrics", {})
    passing = sum(r["passed"] for r in valid)
    for key, actual in (("evaluated", len(tasks)), ("valid", len(valid)), ("passing", passing)):
        if type(metrics.get(key)) is not int or metrics[key] != actual: raise ValueError("EVALUATION_DENOMINATOR_MISMATCH")
    fraction = metrics.get("pass_at_1")
    if not valid:
        if fraction is not None: raise ValueError("EVALUATION_DENOMINATOR_MISMATCH")
    elif type(fraction) not in {int, float} or not math.isfinite(fraction) or not math.isclose(fraction, passing/len(valid)):
        raise ValueError("EVALUATION_DENOMINATOR_MISMATCH")
    return tasks


def compare(baseline, candidate, expected_ids):
    import difflib
    left, right = validate_results(baseline, expected_ids), validate_results(candidate, expected_ids)
    pairs = [{"task_id": a["task_id"], "valid": a["valid"] and b["valid"],
              "baseline": a["passed"], "candidate": b["passed"],
              "diff": "".join(difflib.unified_diff(a["code"].splitlines(True), b["code"].splitlines(True), fromfile="base", tofile="candidate"))}
             for a, b in zip(left, right)]
    comparable = bool(pairs) and all(p["valid"] for p in pairs)
    delta = candidate["metrics"]["pass_at_1"]-baseline["metrics"]["pass_at_1"] if comparable else None
    return {"baseline": baseline["metrics"], "candidate": candidate["metrics"], "paired_tasks": pairs,
            "paired_valid": sum(p["valid"] for p in pairs), "comparable": comparable, "delta": delta,
            "outcome": "inconclusive" if delta is None else "improved_on_evaluated_tasks" if delta > 0 else "regressed" if delta < 0 else "unchanged",
            "generalization_established": False}
