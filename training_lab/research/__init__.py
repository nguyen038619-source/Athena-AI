"""Two research branches with evidence-gated, operator-reviewed candidate selection."""
from .contracts import CandidatePlan, Requirement, ResearchBudget
from .coordinator import run_research
from .selection import select_candidates
from .sources import ExternalBranch, OwnedSourceProvider, source_record

__all__ = ["CandidatePlan", "Requirement", "ResearchBudget", "ExternalBranch", "OwnedSourceProvider", "source_record", "run_research", "select_candidates"]
