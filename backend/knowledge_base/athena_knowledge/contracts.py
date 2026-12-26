"""Immutable, explicitly versioned evidence. Source text and hidden tests are not accepted fields."""
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from .mathematics import finite

VERSION = "1.0.0"
ID = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def utc(value):
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError("UTC_TIMESTAMP_REQUIRED")
    try:
        parsed = datetime.fromisoformat(value[:-1]+"+00:00")
    except ValueError as error:
        raise ValueError("INVALID_TIMESTAMP") from error
    return parsed


def identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError("INVALID_OPAQUE_IDENTIFIER")
    return value


def read_json(path):
    p = Path(path)
    if any(n == ".env" or n.startswith(".env.") for n in (p.name, p.resolve().name)):
        raise ValueError("ENVIRONMENT_FILE_REFUSED")
    if not p.is_file():
        raise ValueError("INPUT_NOT_REGULAR_FILE")
    with p.open("rb") as stream: raw = stream.read(8*1024*1024+1)
    if len(raw) > 8*1024*1024: raise ValueError("INPUT_TOO_LARGE")
    def unique(pairs):
        out = {}
        for key, val in pairs:
            if key in out: raise ValueError("DUPLICATE_JSON_KEY")
            out[key] = val
        return out
    def invalid(_): raise ValueError("NONFINITE_JSON")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def strict(data, names):
    if not isinstance(data, dict) or set(data)-set(names):
        raise ValueError("UNKNOWN_CONTRACT_FIELDS")


@dataclass(frozen=True)
class Scope:
    subject_model_id: str
    checkpoint_id: str
    subject_agent_config_id: str
    evaluation_protocol_id: str
    reference_distribution_id: str
    metric_id: str = "correctness"
    mode: str = "synthetic"
    hardware_snapshot_id: str | None = None
    difficulty_anchor_id: str | None = None

    def __post_init__(self):
        for key, value in asdict(self).items():
            if value is not None: identifier(value)
        if self.mode not in {"synthetic", "empirical"}: raise ValueError("INVALID_MODE")

    @classmethod
    def from_dict(cls, data):
        strict(data, cls.__dataclass_fields__)
        return cls(**data)

    @property
    def key(self): return digest(asdict(self))


@dataclass(frozen=True)
class Task:
    task_id: str
    skill_ids: tuple[str, ...]
    group_id: str
    reference_distribution_id: str = "reference-b0-v1"
    mapping_version: str = "human-v1"
    mapping_source: str = "human"
    difficulty: float | None = None
    difficulty_anchor_id: str | None = None
    signal_probability: float = 1.0
    cost: float | None = 1.0
    cost_unit: str = "assessment"
    split: str = "development"
    approved: bool = True

    def __post_init__(self):
        for value in (self.task_id, self.group_id, self.reference_distribution_id, self.mapping_version, self.cost_unit): identifier(value)
        if not isinstance(self.skill_ids, tuple) or not 1 <= len(self.skill_ids) <= 8 or len(set(self.skill_ids)) != len(self.skill_ids): raise ValueError("INVALID_TASK_SKILLS")
        for skill in self.skill_ids: identifier(skill)
        if self.mapping_source not in {"human", "dataset", "synthetic", "inferred"}: raise ValueError("INVALID_MAPPING_SOURCE")
        if self.difficulty is not None: finite(self.difficulty, -20, 20)
        if self.difficulty_anchor_id is not None: identifier(self.difficulty_anchor_id)
        finite(self.signal_probability, 0, 1)
        if self.cost is not None: finite(self.cost, 0, 1e6)
        if self.split not in {"training", "development", "protected_test", "synthetic", "unknown"} or type(self.approved) is not bool: raise ValueError("INVALID_TASK_POLICY")

    @classmethod
    def from_dict(cls, data):
        strict(data, cls.__dataclass_fields__)
        value = dict(data); value["skill_ids"] = tuple(value["skill_ids"])
        value.setdefault("mapping_source", "inferred"); value.setdefault("approved", False)
        return cls(**value)


@dataclass(frozen=True)
class Evidence:
    evidence_id: str
    scope: Scope
    task: Task
    attempt_id: str
    value: int | float | None
    outcome_status: str
    observed_at: str
    received_at: str
    source_type: str = "synthetic"
    source_ref: str = "fixture"
    content_hash: str = ""
    problem_family_id: str = "fixture-family"
    unit: str = "probability"
    verification_status: str = "verified"
    parent_ids: tuple[str, ...] = ()
    expectation_id: str | None = None
    supersedes: str | None = None
    adaptation_eligible: bool = True
    training_export_eligible: bool = False
    license_status: str = "unknown"
    uncertainty: str | None = None
    provenance: tuple[tuple[str, str], ...] = ()
    complexity_claims_json: str = "[]"
    evaluation_context_json: str = "{}"
    schema_version: str = VERSION

    def __post_init__(self):
        if self.schema_version != VERSION: raise ValueError("UNSUPPORTED_EVIDENCE_VERSION")
        for value in (self.evidence_id, self.attempt_id, self.problem_family_id, self.source_type, self.source_ref): identifier(value)
        if not isinstance(self.scope, Scope) or not isinstance(self.task, Task): raise ValueError("TYPED_SCOPE_TASK_REQUIRED")
        utc(self.observed_at); utc(self.received_at)
        if utc(self.received_at) < utc(self.observed_at): raise ValueError("RECEIVED_BEFORE_OBSERVED")
        if self.value is not None:
            finite(self.value, 0)
            if self.scope.metric_id == "correctness" and (type(self.value) is not int or self.value not in (0, 1)): raise ValueError("BINARY_CORRECTNESS_REQUIRED")
        if self.scope.metric_id == "correctness" and self.unit != "probability": raise ValueError("CORRECTNESS_UNIT_MISMATCH")
        if self.scope.metric_id == "runtime" and self.unit != "seconds": raise ValueError("RUNTIME_UNIT_MISMATCH")
        if self.scope.metric_id == "memory" and self.unit != "bytes": raise ValueError("MEMORY_UNIT_MISMATCH")
        if self.scope.metric_id in {"runtime", "memory"} and self.value is not None and (self.value <= 0 or self.scope.hardware_snapshot_id is None): raise ValueError("PERFORMANCE_CONTEXT_OR_VALUE_INVALID")
        if self.scope.metric_id == "memory" and self.value is not None and type(self.value) is not int: raise ValueError("INTEGER_MEMORY_REQUIRED")
        if self.unit not in {"probability", "seconds", "bytes", "count", "unitless"}: raise ValueError("UNSUPPORTED_EVIDENCE_UNIT")
        allowed = {"accepted", "wrong_answer", "compile_error", "runtime_error", "timeout", "memory_limit", "output_limit", "infrastructure_error", "invalid_spec", "unavailable", "source_observation"}
        if self.outcome_status not in allowed: raise ValueError("INVALID_OUTCOME_STATUS")
        if self.verification_status not in {"verified", "empirical", "inferred", "hypothesis", "unknown", "invalid"}: raise ValueError("INVALID_VERIFICATION_STATUS")
        if self.license_status not in {"permitted", "unknown", "denied"}: raise ValueError("INVALID_LICENSE_STATUS")
        if type(self.adaptation_eligible) is not bool or type(self.training_export_eligible) is not bool: raise ValueError("INVALID_ELIGIBILITY")
        if not isinstance(self.parent_ids, tuple) or len(self.parent_ids) > 32 or len(set(self.parent_ids)) != len(self.parent_ids): raise ValueError("INVALID_LINEAGE")
        for parent in self.parent_ids: identifier(parent)
        if self.evidence_id in self.parent_ids: raise ValueError("SELF_PARENT")
        if self.expectation_id is not None: identifier(self.expectation_id)
        if self.supersedes is not None:
            identifier(self.supersedes)
            if self.supersedes not in self.parent_ids: raise ValueError("CORRECTION_REQUIRES_PARENT")
        if self.content_hash and not re.fullmatch("[a-f0-9]{64}", self.content_hash): raise ValueError("INVALID_CONTENT_HASH")
        if self.task.reference_distribution_id != self.scope.reference_distribution_id: raise ValueError("REFERENCE_DISTRIBUTION_MISMATCH")
        if self.task.difficulty is not None and self.task.difficulty_anchor_id != self.scope.difficulty_anchor_id: raise ValueError("DIFFICULTY_ANCHOR_MISMATCH")
        for encoded, kind in ((self.complexity_claims_json, list), (self.evaluation_context_json, dict)):
            if len(encoded) > 131072 or not isinstance(json.loads(encoded), kind): raise ValueError("INVALID_AUXILIARY_CONTRACT")
        if self.uncertainty is not None and len(self.uncertainty) > 1024: raise ValueError("UNCERTAINTY_DESCRIPTION_TOO_LARGE")
        if not isinstance(self.provenance, tuple) or len(self.provenance) > 32: raise ValueError("INVALID_PROVENANCE")
        for pair in self.provenance:
            if len(pair) != 2 or not all(isinstance(v, str) and 0 < len(v) <= 2048 for v in pair): raise ValueError("INVALID_PROVENANCE_PAIR")
            if any(v.startswith(("/", "C:\\")) or re.search(r"(?i)(?:api[_-]?key|password|secret|token)\s*[:=]|sk-[a-z0-9_-]{12,}", v) for v in pair): raise ValueError("PRIVATE_METADATA_REFUSED")

    def to_dict(self): return asdict(self)

    @classmethod
    def from_dict(cls, data):
        strict(data, cls.__dataclass_fields__)
        if data.get("schema_version") != VERSION: raise ValueError("EXPLICIT_EVIDENCE_VERSION_REQUIRED")
        value = dict(data); value["scope"] = Scope.from_dict(value["scope"]); value["task"] = Task.from_dict(value["task"])
        value.setdefault("verification_status", "unknown"); value.setdefault("adaptation_eligible", False)
        value["parent_ids"] = tuple(value.get("parent_ids", ())); value["provenance"] = tuple(tuple(p) for p in value.get("provenance", ()))
        return cls(**value)


@dataclass(frozen=True)
class Taxonomy:
    version: str = "skills-v1"
    skills: tuple[tuple[str, str | None, str], ...] = (("algorithms.graph.traversal", None, "Graph reachability/traversal under explicit constraints"),
        ("algorithms.sorting", None, "Sorting correctness and implementation"), ("algorithms.binary_search", None, "Monotonic interval search and boundaries"))
    prerequisites: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        identifier(self.version)
        if not isinstance(self.skills, tuple) or not isinstance(self.prerequisites, tuple) or any(not isinstance(row, tuple) or len(row) != 3 for row in self.skills): raise ValueError("IMMUTABLE_TAXONOMY_REQUIRED")
        ids = [identifier(row[0]) for row in self.skills]
        if len(ids) != len(set(ids)) or not 1 <= len(ids) <= 128: raise ValueError("INVALID_TAXONOMY")
        edges = [(row[0], row[1]) for row in self.skills if row[1] is not None] + list(self.prerequisites)
        for a, b in edges:
            if a not in ids or b not in ids: raise ValueError("DANGLING_TAXONOMY_EDGE")
        def visit(node, path):
            if node in path: raise ValueError("TAXONOMY_CYCLE")
            for a, b in edges:
                if a == node: visit(b, path | {node})
        for node in ids: visit(node, set())


@dataclass(frozen=True)
class Configuration:
    schema_version: str = VERSION
    prior_alpha: int = 2
    prior_beta: int = 2
    grid_size: int = 201
    policy_ids: tuple[str, ...] = ("beta_reference_v1", "grid_noise_v1")
    minimum_evidence: int = 5
    decision_probability: float = .95
    maximum_interval_width: float = .6
    discount: float = .98
    max_events: int = 10000

    def __post_init__(self):
        if self.schema_version != VERSION: raise ValueError("UNSUPPORTED_CONFIGURATION")
        for p in (self.prior_alpha, self.prior_beta):
            if type(p) is not int or not 1 <= p <= 100: raise ValueError("INTEGER_PRIOR_REQUIRED")
        if type(self.grid_size) is not int or not 21 <= self.grid_size <= 2001: raise ValueError("INVALID_GRID_SIZE")
        if not isinstance(self.policy_ids, tuple) or not self.policy_ids or len(set(self.policy_ids)) != len(self.policy_ids) or set(self.policy_ids)-{"beta_reference_v1", "grid_noise_v1", "grid_difficulty_v1", "grid_discount_v1"}: raise ValueError("UNKNOWN_OR_MUTABLE_POLICY_LIST")
        finite(self.decision_probability, .5, .999); finite(self.maximum_interval_width, .01, 1); finite(self.discount, .9, 1)
        if type(self.minimum_evidence) is not int or self.minimum_evidence < 1 or type(self.max_events) is not int or not 1 <= self.max_events <= 100000: raise ValueError("INVALID_STATE_BUDGET")
