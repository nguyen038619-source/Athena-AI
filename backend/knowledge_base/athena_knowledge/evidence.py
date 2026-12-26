"""Eligibility, comparability, dependence and leakage rules; no statistical/private engine state."""
from dataclasses import asdict
import math
from .contracts import Evidence, Scope, Task, canonical


def comparability(left, right, metric="correctness"):
    """Comparison contexts must be explicit; hardware is necessary, not sufficient, for performance."""
    required = ["task_definition", "protocol", "generation_limits", "agent_configuration"]
    if metric in {"runtime", "memory"}:
        required += ["hardware_snapshot_id", "compiler_flags", "runtime_version", "input_size", "workload", "measurement_scope", "execution_conditions"]
    missing = [k for k in required if k not in left or k not in right or left[k] is None or right[k] is None]
    differences = [k for k in required if k not in missing and left[k] != right[k]]
    return {"status": "not_comparable" if missing or differences else "comparable", "missing": missing, "differences": differences,
            "normalization_assumptions": [], "reason": "MISSING_OR_DIFFERENT_CONTEXT" if missing or differences else None}


def runtime_comparison(expected, actual, left, right, outcome="accepted", direction="lower_is_better"):
    if direction not in {"lower_is_better", "higher_is_better"}: raise ValueError("INVALID_TARGET_DIRECTION")
    result = comparability(left, right, "runtime")
    if result["status"] != "comparable" or outcome == "timeout" or expected is None or actual is None:
        return {"comparison": result, "residual_seconds": None, "log_ratio": None, "surprise": None,
                "reason": "CENSORED_TIMEOUT" if outcome == "timeout" else "MISSING_OR_INCOMPARABLE_METRIC"}
    if type(expected) not in {int, float} or type(actual) not in {int, float} or not all(math.isfinite(x) and x > 0 for x in (expected, actual)):
        raise ValueError("POSITIVE_FINITE_RUNTIME_REQUIRED")
    residual = actual-expected
    return {"comparison": result, "residual_seconds": residual, "log_ratio": math.log(actual/expected), "surprise": None,
            "degradation_shortfall_seconds": max(0, residual if direction == "lower_is_better" else -residual),
            "reason": "NO_CONTINUOUS_PREDICTIVE_DISTRIBUTION"}


def local_reasons(evidence):
    reasons = []
    if evidence.task.split not in {"development", "synthetic"}: reasons.append("NON_ADAPTIVE_SPLIT")
    if not evidence.adaptation_eligible: reasons.append("ADAPTATION_PERMISSION_DENIED")
    if evidence.verification_status != "verified": reasons.append("UNVERIFIED_OR_INVALID")
    if evidence.scope.metric_id != "correctness": reasons.append("UNSUPPORTED_LIKELIHOOD_METRIC")
    if evidence.value is None: reasons.append("MISSING_OUTCOME")
    if evidence.outcome_status in {"infrastructure_error", "invalid_spec", "unavailable", "source_observation"}: reasons.append("NOT_STUDENT_CAPABILITY_EVIDENCE")
    if evidence.scope.metric_id == "correctness" and evidence.value is not None:
        if evidence.outcome_status == "accepted" and evidence.value != 1 or evidence.outcome_status in {"wrong_answer", "compile_error", "runtime_error", "timeout", "memory_limit", "output_limit"} and evidence.value != 0:
            reasons.append("OUTCOME_VALUE_CONTRADICTION")
    if len(evidence.task.skill_ids) != 1: reasons.append("AMBIGUOUS_MULTI_SKILL")
    if evidence.task.mapping_source == "inferred": reasons.append("UNVERIFIED_SKILL_MAPPING")
    if evidence.task.difficulty is not None and evidence.task.difficulty_anchor_id is None: reasons.append("DIFFICULTY_ANCHOR_MISSING")
    return reasons


def evidence_plan(events):
    """First eligible attempt per transitive component; ancestry and copied-content taint is conservative."""
    evidence = [Evidence.from_dict(row["payload"]) for row in events if row["kind"] == "evidence"]
    by_id = {e.evidence_id: e for e in evidence}
    superseded = {e.supersedes for e in evidence if e.supersedes}
    taint = {e.evidence_id: e.task.split == "protected_test" or e.verification_status == "invalid" for e in evidence}
    children, hashes = {}, {}
    for e in evidence:
        for parent in e.parent_ids: children.setdefault(parent, []).append(e.evidence_id)
        if e.content_hash: hashes.setdefault(e.content_hash, []).append(e.evidence_id)
    queue = [key for key, value in taint.items() if value]
    while queue:
        key = queue.pop()
        neighbors = list(children.get(key, ()))
        if by_id[key].content_hash: neighbors.extend(hashes.pop(by_id[key].content_hash, ()))
        for other in neighbors:
            if not taint[other]: taint[other] = True; queue.append(other)
    roots = {}
    def root(item):
        roots.setdefault(item, item)
        while roots[item] != item:
            roots[item] = roots[roots[item]]
            item = roots[item]
        return item
    def union(a, b):
        a, b = root(a), root(b)
        if a != b: roots[max(a, b)] = min(a, b)
    for e in evidence:
        prefix = e.scope.key+":"+canonical(e.task.skill_ids)
        tokens = [prefix+":event:"+e.evidence_id, prefix+":task:"+e.task.task_id, prefix+":group:"+e.task.group_id]
        if e.content_hash: tokens.append(prefix+":hash:"+e.content_hash)
        for p in e.parent_ids:
            parent = by_id.get(p)
            if parent and parent.scope == e.scope and parent.task.skill_ids == e.task.skill_ids: tokens.append(prefix+":event:"+p)
        for token in tokens[1:]: union(tokens[0], token)
    used, rows, applied = set(), [], []
    for e in evidence:
        reasons = local_reasons(e)
        if e.evidence_id in superseded: reasons.append("SUPERSEDED_BY_CORRECTION")
        if taint[e.evidence_id]: reasons.append("RESTRICTED_ANCESTRY_OR_CONTENT")
        group = root(e.scope.key+":"+canonical(e.task.skill_ids)+":event:"+e.evidence_id)
        if not reasons and group in used: reasons.append("DEPENDENCE_COMPONENT_ALREADY_COUNTED")
        if not reasons: used.add(group); applied.append(e.evidence_id)
        rows.append({"evidence": e, "reasons": tuple(reasons), "component": group, "tainted": taint[e.evidence_id]})
    return rows, tuple(applied)


def exportable(evidence, all_evidence):
    indexed = {e.evidence_id: e for e in all_evidence}
    seen = set()
    def allowed(e):
        if e.evidence_id in seen: return True
        seen.add(e.evidence_id)
        if e.task.split not in {"training", "development"} or e.license_status != "permitted" or not e.training_export_eligible or e.verification_status != "verified" or not e.content_hash: return False
        return all(p in indexed and allowed(indexed[p]) for p in e.parent_ids)
    blocked_hashes = {e.content_hash for e in all_evidence if e.content_hash and (e.task.split == "protected_test" or e.verification_status == "invalid")}
    return evidence.content_hash not in blocked_hashes and allowed(evidence)


class DirectEvidenceGate:
    """Small storage-free append/reduce facade for independently called engines."""
    def __init__(self, maximum): self.events, self.ids, self.maximum = [], {}, maximum

    def append(self, evidence):
        if not isinstance(evidence, Evidence): raise ValueError("TYPED_EVIDENCE_REQUIRED")
        value = canonical(evidence.to_dict())
        if evidence.evidence_id in self.ids:
            if self.ids[evidence.evidence_id] != value: raise ValueError("CONFLICTING_EVIDENCE_ID")
            return None
        if len(self.events) >= self.maximum: raise ValueError("EVENT_BUDGET_EXCEEDED")
        if any(p not in self.ids for p in evidence.parent_ids): raise ValueError("MISSING_EVIDENCE_PARENT")
        self.ids[evidence.evidence_id] = value
        self.events.append({"seq": len(self.events)+1, "kind": "evidence", "payload": evidence.to_dict()})
        return evidence_plan(self.events)[0]
