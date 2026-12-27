"""Serial, bounded branch orchestration with an independent first proposal."""
from copy import deepcopy
from datetime import datetime, timezone
import time
from .contracts import CandidatePlan, Requirement, ResearchBudget
from .selection import select_candidates
from .sources import ExternalBranch, OwnedSourceProvider
from ..contracts import VERSION


def run_research(requirement, budget, *, independent, external=None, cancel=None, clock=time.monotonic):
    requirement = Requirement.from_dict(requirement.to_dict() if isinstance(requirement, Requirement) else requirement)
    budget = ResearchBudget.from_dict(budget.to_dict() if isinstance(budget, ResearchBudget) else budget)
    if external is not None and not isinstance(external, ExternalBranch): raise ValueError("TYPED_EXTERNAL_BRANCH_REQUIRED")
    events, candidates, sources = [], [], []
    branches = {"branch_a": {"origin": "external_research", "status": "unavailable", "reason": "CRAWLER_OR_APPROVED_SOURCE_UNAVAILABLE"},
                "branch_b": {"origin": "independent_engineering", "status": "unavailable", "reason": "INDEPENDENT_PROPOSER_UNAVAILABLE"}}
    started = clock()
    def event(kind, payload):
        events.append({"schema_version": VERSION, "sequence": len(events)+1, "source": "research_coordinator", "type": kind,
                       "timestamp": datetime.now(timezone.utc).isoformat(), "requirement_id": requirement.requirement_id,
                       "payload": deepcopy(payload), "fixture": requirement.fixture})
    def boundary():
        if cancel is not None and (cancel() if callable(cancel) else cancel.is_set()): raise ValueError("RESEARCH_CANCELLED")
        if clock()-started > budget.max_seconds: raise ValueError("RESEARCH_RUNTIME_BUDGET_EXCEEDED")
    def propose(branch, callback, context):
        if not callable(callback): return
        if len(candidates) >= budget.max_candidates:
            branches[branch].update(status="budget_exceeded", reason="RESEARCH_CANDIDATE_BUDGET_EXCEEDED")
            event("branch_stopped", {"branch": branch, "reason": "RESEARCH_CANDIDATE_BUDGET_EXCEEDED"})
            return
        boundary(); event("branch_started", {"branch": branch})
        tick = clock(); branches[branch] = dict(branches[branch], status="running", reason=None)
        try:
            proposal = callback(deepcopy(context))
            boundary()
            candidate = CandidatePlan.from_dict(proposal.to_dict() if isinstance(proposal, CandidatePlan) else proposal, requirement, budget)
            if candidate.origin != branches[branch]["origin"]: raise ValueError("CANDIDATE_BRANCH_ORIGIN_MISMATCH")
            if candidate.origin == "external_research":
                available = {s["source_id"]: s for s in sources}
                if set(candidate.source_ids)-set(available): raise ValueError("CANDIDATE_SOURCE_NOT_ACQUIRED")
                for provenance in candidate.provenance:
                    source = available[provenance["source_id"]]
                    if any(provenance[k] != source[k] for k in ("revision", "license", "attribution")):
                        raise ValueError("CANDIDATE_SOURCE_PROVENANCE_MISMATCH")
            if len(candidates) >= budget.max_candidates: raise ValueError("RESEARCH_CANDIDATE_BUDGET_EXCEEDED")
            if any(c.candidate_id == candidate.candidate_id for c in candidates): raise ValueError("DUPLICATE_RESEARCH_CANDIDATE")
            candidates.append(candidate)
            branches[branch].update(status="completed", reason=None, candidate_id=candidate.candidate_id)
            event("candidate_proposed", {"branch": branch, "candidate_id": candidate.candidate_id, "verification_status": "pending"})
        except Exception as error:
            reason = str(error) if isinstance(error, ValueError) and str(error).isupper() and len(str(error)) <= 128 else "RESEARCH_PROPOSER_FAILED"
            branches[branch].update(status="cancelled" if reason == "RESEARCH_CANCELLED" else "budget_exceeded" if "BUDGET" in reason else "failed", reason=reason)
            event("branch_stopped", {"branch": branch, "reason": reason})
        finally: branches[branch]["elapsed_seconds"] = max(0.0, clock()-tick)
    common = {"requirement": requirement.to_dict(), "budget": budget.to_dict()}
    # Branch B completes before any Branch A source is acquired, even in fixture mode.
    try:
        boundary()
        propose("branch_b", independent, common)
        boundary()
        if external is not None:
            tick = clock()
            try:
                sources = OwnedSourceProvider(external.provider.acquire(requirement, budget)).acquire(requirement, budget)
                boundary()
                if not sources:
                    event("source_unavailable", {"branch": "branch_a", "reason": "APPROVED_SOURCE_SNAPSHOT_EMPTY"})
                    branches["branch_a"]["reason"] = "APPROVED_SOURCE_SNAPSHOT_EMPTY"
                else:
                    event("source_snapshot_validated", {"source_ids": [r["source_id"] for r in sources], "provider": "operator_approved_snapshot", "live_github_crawl": False})
                    propose("branch_a", external.propose, dict(common, sources=deepcopy(sources)))
            except Exception as error:
                reason = str(error) if isinstance(error, ValueError) and str(error).isupper() and len(str(error)) <= 128 else "RESEARCH_SOURCE_UNAVAILABLE"
                branches["branch_a"].update(status="cancelled" if reason == "RESEARCH_CANCELLED" else "budget_exceeded" if "BUDGET" in reason else "failed", reason=reason)
                event("source_unavailable", {"branch": "branch_a", "reason": reason})
            branches["branch_a"]["elapsed_seconds"] = max(0.0, clock()-tick)
        boundary()
        status = "completed" if candidates else "unavailable"
    except ValueError as error:
        status = "cancelled" if str(error) == "RESEARCH_CANCELLED" else "budget_exceeded"
        event("research_stopped", {"reason": str(error)})
    return {"schema_version": VERSION, "requirement_id": requirement.requirement_id, "status": status,
            "branches": branches, "candidates": [c.to_dict() for c in candidates], "sources": deepcopy(sources),
            "events": events, "elapsed_seconds": max(0.0, clock()-started), "fixture": requirement.fixture,
            "scheduling": "independent_initial_proposal_then_external_research_serialized",
            "selection": select_candidates(requirement, candidates)}
