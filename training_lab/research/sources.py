"""Approved local records only; this module does not fetch GitHub or execute code."""
from dataclasses import dataclass
from copy import deepcopy
import hashlib
from pathlib import PurePosixPath
import re
from .contracts import LICENSES, Requirement, ResearchBudget, text
from ..contracts import fields, identifier


def source_record(value, requirement, budget):
    fields(value, ("source_id", "repository", "revision", "path", "license", "attribution", "approved", "training_eligible", "code", "fixture"), ("content_hash",))
    identifier(value["source_id"])
    if value["approved"] is not True: raise ValueError("SOURCE_NOT_ELIGIBLE")
    if type(value["training_eligible"]) is not bool: raise ValueError("SOURCE_EXPORT_POLICY_REQUIRED")
    if value["license"] not in LICENSES: raise ValueError("SOURCE_LICENSE_UNRESOLVED")
    if type(value["fixture"]) is not bool or value["fixture"] != requirement.fixture: raise ValueError("RESEARCH_FIXTURE_MODE_MISMATCH")
    for key, limit in (("repository", 256), ("revision", 128), ("path", 256), ("attribution", 512)): text(value[key], limit)
    path = PurePosixPath(value["path"])
    if path.is_absolute() or ".." in path.parts or "\\" in value["path"] or ":" in value["path"]:
        raise ValueError("SOURCE_PATH_REFUSED")
    if path.name == ".env" or path.name.startswith(".env."): raise ValueError("SECRET_SOURCE_REFUSED")
    code = text(value["code"], budget.max_source_bytes, "SOURCE_BUDGET_EXCEEDED")
    if len(code.encode()) > budget.max_source_bytes: raise ValueError("SOURCE_BUDGET_EXCEEDED")
    if re.search(r"(?i)(BEGIN .*PRIVATE KEY|ak_athena_|(?:api_key|password|access_token)\s*[:=]\s*['\"]?\w{8})", code):
        raise ValueError("POSSIBLE_SOURCE_SECRET_REFUSED")
    content_hash = hashlib.sha256(code.encode()).hexdigest()
    if "content_hash" in value and value["content_hash"] != content_hash: raise ValueError("SOURCE_HASH_MISMATCH")
    return dict(deepcopy(value), content_hash=content_hash)


class OwnedSourceProvider:
    """An operator-provided approved snapshot, not an implemented live crawler."""
    def __init__(self, records): self.records = deepcopy(records)

    def acquire(self, requirement, budget):
        if not isinstance(requirement, Requirement): requirement = Requirement.from_dict(requirement)
        if not isinstance(budget, ResearchBudget): budget = ResearchBudget.from_dict(budget)
        if not isinstance(self.records, list) or len(self.records) > 16: raise ValueError("INVALID_SOURCE_SNAPSHOT")
        rows = [source_record(row, requirement, budget) for row in self.records]
        if len({r["source_id"] for r in rows}) != len(rows): raise ValueError("DUPLICATE_RESEARCH_SOURCE")
        if sum(len(r["code"].encode()) for r in rows) > budget.max_source_bytes: raise ValueError("SOURCE_BUDGET_EXCEEDED")
        return rows


@dataclass(frozen=True)
class ExternalBranch:
    provider: object
    propose: object
