"""Standalone CPU-only statistical evidence learning. No neural/runtime dependency."""
from .contracts import Evidence, Scope, Task, Taxonomy, Configuration
from .impression import ImpressionEngine
from .skill_gap import SkillGapEngine
from .runtime import KnowledgeRuntime

__version__ = "1.0.0"
__all__ = ["Evidence", "Scope", "Task", "Taxonomy", "Configuration", "ImpressionEngine", "SkillGapEngine", "KnowledgeRuntime"]
