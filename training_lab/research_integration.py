"""Approved local research inputs; callbacks never execute candidate code."""
from copy import deepcopy
import time
from .contracts import fields, digest


def validate_input(data, cfg):
    from .research import Requirement, ResearchBudget, CandidatePlan
    fields(data, ("requirement", "budget", "sources", "independent_candidate", "external_candidate"), ("task_id",))
    requirement = Requirement.from_dict(data["requirement"])
    budget = ResearchBudget.from_dict(data["budget"])
    if requirement.objective != cfg["objective"]: raise ValueError("RESEARCH_OBJECTIVE_MISMATCH")
    if requirement.fixture != (cfg["mode"] in {"scaffold", "fixture"}): raise ValueError("RESEARCH_FIXTURE_MODE_MISMATCH")
    for key in ("max_seconds", "max_steps", "max_tokens", "max_memory_bytes"):
        if getattr(budget, key) > cfg["budget"][key]: raise ValueError("RESEARCH_OUTSIDE_RUN_BUDGET")
    if not isinstance(data["sources"], list): raise ValueError("INVALID_RESEARCH_SOURCES")
    for key, origin in (("independent_candidate", "independent_engineering"), ("external_candidate", "external_research")):
        candidate = CandidatePlan.from_dict(data[key], requirement, budget)
        if candidate.origin != origin: raise ValueError("RESEARCH_BRANCH_ORIGIN_MISMATCH")
    return requirement, budget


def run(lab, run_id):
    from .research import OwnedSourceProvider, ExternalBranch, run_research, select_candidates
    from .contracts import read
    from .model_artifacts import resolve_controller
    from .storage import atomic
    state = lab.store.get(run_id); cfg = state["manifest"]["config"]
    data = read(lab.store.path(run_id, "research/input.json"))
    if digest(data) != state["manifest"]["research"]["hash"]: raise ValueError("RESEARCH_SNAPSHOT_CHANGED")
    requirement, budget = validate_input(data, cfg)
    deadline = time.monotonic()+budget.max_seconds
    def remaining():
        value = deadline-time.monotonic()
        if value <= 0: raise ValueError("RESEARCH_RUNTIME_BUDGET_EXCEEDED")
        return value
    def proposal(payload, key, origin):
        if not cfg.get("teacher_id"): return deepcopy(data[key])
        return lab._worker(run_id, "research_proposal", **resolve_controller(lab.store, state["manifest"]["teacher"], lab.model_root),
            research_payload=payload, candidate_template=data[key], branch_origin=origin,
            job_timeout_seconds=remaining(), generation_max_tokens=max(1, min(1024, budget.max_tokens//2)),
            development_evidence=lab.store.get(run_id).get("feedback", {}).get("baseline", {"status": "not_available"}))["candidate"]
    class Cancel:
        def is_set(self): return lab.store.get(run_id)["state"] == "CANCELLED"
    report = run_research(requirement, budget,
        independent=lambda payload: proposal(payload, "independent_candidate", "independent_engineering"),
        external=ExternalBranch(OwnedSourceProvider(data["sources"]),
            lambda payload: proposal(payload, "external_candidate", "external_research")), cancel=Cancel())
    if lab.store.get(run_id)["state"] == "CANCELLED": raise ValueError("CANCELLED")
    if data.get("task_id") and any(c["intervention_type"] == "software_optimization" for c in report["candidates"]):
        results = lab._worker(run_id, "research_evaluate", research_candidates=report["candidates"], research_task_id=data["task_id"],
                              research_requirement=data["requirement"], job_timeout_seconds=remaining())
        report["selection"] = select_candidates(requirement, report["candidates"], codejudge_reports=results["reports"])
        report["evaluation"] = results
    report["execution_origin"] = "local_controller" if cfg.get("teacher_id") else "operator_provided"
    report["acquisition"] = "approved_local_sources_only"
    report["limitations"] = ["No live GitHub crawl was performed.",
        "Operator-provided proposals do not establish blind model independence.",
        "Training strategies remain unverified until matched checkpoint experiments complete."]
    atomic(lab.store.path(run_id, "research/selection.json"), report)
    lab.store.update(run_id, "research_recorded", {"execution_origin": report["execution_origin"], "candidates": len(report["candidates"])},
                     research=report, artifacts=["research/selection.json"])
    return report
