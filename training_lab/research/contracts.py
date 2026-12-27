"""Strict proposal contracts. Proposals never grant execution or training authority."""
from dataclasses import asdict, dataclass
from copy import deepcopy
import re
from ..contracts import VERSION, bounded, fields, identifier

LICENSES = frozenset({"owned", "CC0-1.0", "MIT", "Apache-2.0", "BSD-3-Clause"})
ORIGINS = frozenset({"external_research", "independent_engineering"})
INTERVENTIONS = frozenset({"software_optimization", "training_strategy", "model_parameter_update"})


def text(value, limit, code="INVALID_RESEARCH_TEXT"):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit: raise ValueError(code)
    return value


def ids(value, *, required=False):
    if not isinstance(value, list) or (required and not value) or len(value) > 64 or any(not isinstance(v, str) for v in value) or len(set(value)) != len(value):
        raise ValueError("INVALID_RESEARCH_IDS")
    for item in value: identifier(item)
    return tuple(value)


def skills(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 64 or any(not isinstance(v, str) for v in value) or len(set(value)) != len(value): raise ValueError("INVALID_RESEARCH_SKILLS")
    if any(not isinstance(v, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", v) for v in value): raise ValueError("INVALID_RESEARCH_SKILLS")
    return tuple(value)


@dataclass(frozen=True)
class ResearchBudget:
    max_seconds: float = 30.0
    max_candidates: int = 2
    max_source_bytes: int = 131072
    max_steps: int = 8
    max_tokens: int = 8192
    max_memory_bytes: int = 6442450944

    def __post_init__(self):
        bounded(self.max_seconds, .001, 3600)
        for key, high in (("max_candidates", 2), ("max_source_bytes", 1048576), ("max_steps", 1000),
                          ("max_tokens", 1000000), ("max_memory_bytes", 8589934592)):
            bounded(getattr(self, key), 1, high, True)

    @classmethod
    def from_dict(cls, value):
        fields(value, (), cls.__dataclass_fields__)
        return cls(**value)

    def to_dict(self): return asdict(self)


@dataclass(frozen=True)
class Requirement:
    schema_version: str
    requirement_id: str
    objective: str
    skill_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    baseline_artifact: str
    evaluation_protocol: str
    hardware_snapshot_id: str | None
    fixture: bool

    @classmethod
    def from_dict(cls, value):
        fields(value, cls.__dataclass_fields__)
        if value["schema_version"] != VERSION: raise ValueError("RESEARCH_SCHEMA_VERSION_MISMATCH")
        for key in ("requirement_id", "baseline_artifact", "evaluation_protocol"): identifier(value[key])
        if value["hardware_snapshot_id"] is not None: identifier(value["hardware_snapshot_id"])
        if type(value["fixture"]) is not bool: raise ValueError("FIXTURE_FLAG_REQUIRED")
        return cls(**dict(value, objective=text(value["objective"], 2000),
                          skill_ids=skills(value["skill_ids"]), evidence_ids=ids(value["evidence_ids"], required=True)))

    def to_dict(self):
        result = asdict(self)
        result["skill_ids"], result["evidence_ids"] = list(self.skill_ids), list(self.evidence_ids)
        return result


@dataclass(frozen=True)
class CandidatePlan:
    schema_version: str
    candidate_id: str
    origin: str
    intervention_type: str
    requirement_id: str
    evidence_ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    license: str
    provenance: tuple[dict, ...]
    baseline_artifact: str
    language: str | None
    code: str | None
    configuration: dict
    expected_outcome: str
    resource_budget: dict
    verification_status: str
    fixture: bool

    @classmethod
    def from_dict(cls, value, requirement, budget=None):
        fields(value, cls.__dataclass_fields__)
        if not isinstance(requirement, Requirement): requirement = Requirement.from_dict(requirement)
        if value["schema_version"] != VERSION: raise ValueError("RESEARCH_SCHEMA_VERSION_MISMATCH")
        identifier(value["candidate_id"])
        if value["origin"] not in ORIGINS: raise ValueError("INVALID_CANDIDATE_ORIGIN")
        if value["intervention_type"] not in INTERVENTIONS: raise ValueError("UNSUPPORTED_RESEARCH_INTERVENTION")
        if value["requirement_id"] != requirement.requirement_id or value["baseline_artifact"] != requirement.baseline_artifact:
            raise ValueError("CANDIDATE_REQUIREMENT_MISMATCH")
        evidence = ids(value["evidence_ids"], required=True)
        if set(evidence)-set(requirement.evidence_ids): raise ValueError("MISSING_CANDIDATE_EVIDENCE")
        source_ids = ids(value["source_ids"])
        if value["license"] not in LICENSES: raise ValueError("CANDIDATE_LICENSE_UNRESOLVED")
        if type(value["fixture"]) is not bool or value["fixture"] != requirement.fixture: raise ValueError("RESEARCH_FIXTURE_MODE_MISMATCH")
        if value["verification_status"] != "pending": raise ValueError("CONTROLLER_CANNOT_SELF_VERIFY")
        proposed = ResearchBudget.from_dict(value["resource_budget"])
        if budget is not None:
            if not isinstance(budget, ResearchBudget): budget = ResearchBudget.from_dict(budget)
            if any(getattr(proposed, k) > getattr(budget, k) for k in ResearchBudget.__dataclass_fields__):
                raise ValueError("CANDIDATE_RESOURCE_BUDGET_EXCEEDED")
        config = value["configuration"]
        if not isinstance(config, dict): raise ValueError("INVALID_CANDIDATE_CONFIGURATION")
        if value["intervention_type"] == "software_optimization":
            if value["language"] not in {"python", "cpp"}: raise ValueError("INVALID_CANDIDATE_LANGUAGE")
            text(value["code"], min(262144, proposed.max_source_bytes), "INVALID_CANDIDATE_CODE")
            if len(value["code"].encode()) > proposed.max_source_bytes: raise ValueError("CANDIDATE_SOURCE_BUDGET_EXCEEDED")
            if config: raise ValueError("SOFTWARE_CONFIGURATION_UNSUPPORTED")
        else:
            if value["code"] is not None or value["language"] is not None: raise ValueError("TRAINING_CODE_EXECUTION_REFUSED")
            fields(config, (), ("steps", "learning_rate", "rank", "sequence_length", "target_modules", "device"))
            if not config: raise ValueError("TRAINING_CONFIGURATION_REQUIRED")
            for key, low, high, integer in (("steps", 1, proposed.max_steps, True), ("learning_rate", 1e-6, .1, False),
                                            ("rank", 1, 16, True), ("sequence_length", 16, 512, True)):
                if key in config: bounded(config[key], low, high, integer)
            if "device" in config and config["device"] not in {"cpu", "cuda"}: raise ValueError("INVALID_CANDIDATE_DEVICE")
            if "target_modules" in config:
                values = config["target_modules"]
                if not isinstance(values, list) or not 1 <= len(values) <= 8 or any(v not in {"q_proj", "k_proj", "v_proj", "o_proj", "c_attn", "c_proj"} for v in values):
                    raise ValueError("INVALID_CANDIDATE_TARGETS")
        provenance = value["provenance"]
        if not isinstance(provenance, list) or len(provenance) > 16: raise ValueError("INVALID_CANDIDATE_PROVENANCE")
        for row in provenance:
            fields(row, ("source_id", "revision", "license", "attribution"))
            identifier(row["source_id"]); text(row["revision"], 128); text(row["attribution"], 512)
            if row["license"] not in LICENSES: raise ValueError("CANDIDATE_LICENSE_UNRESOLVED")
        if len({p["source_id"] for p in provenance}) != len(provenance): raise ValueError("DUPLICATE_CANDIDATE_PROVENANCE")
        if value["origin"] == "external_research":
            if not source_ids or set(source_ids) != {p["source_id"] for p in provenance}: raise ValueError("EXTERNAL_PROVENANCE_REQUIRED")
        elif source_ids or provenance or value["license"] != "owned": raise ValueError("INDEPENDENT_SOURCE_CONTAMINATION")
        return cls(**dict(value, evidence_ids=evidence, source_ids=source_ids, provenance=tuple(deepcopy(provenance)),
                          configuration=deepcopy(config), resource_budget=proposed.to_dict(),
                          expected_outcome=text(value["expected_outcome"], 1000)))

    def to_dict(self):
        result = asdict(self)
        for key in ("evidence_ids", "source_ids", "provenance"): result[key] = list(result[key])
        return result
