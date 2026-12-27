"""Owned/approved source snapshots; strict family and normalized-code separation."""
import hashlib
import re
from .contracts import fields, identifier, skill_identifier, digest, read

LICENSES = {"owned", "CC0-1.0", "MIT", "Apache-2.0", "BSD-3-Clause"}


def code_hash(text):
    return hashlib.sha256(re.sub(r"\s+", "", text).encode()).hexdigest()


def snapshot(dataset_path, evaluation_path, *, require_reports=False):
    dataset, evaluation = read(dataset_path), read(evaluation_path)
    fields(dataset, ("schema_version", "records"), ("role",))
    if dataset.get("role", "student") != "student": raise ValueError("STUDENT_DATASET_REQUIRED")
    fields(evaluation, ("schema_version", "tasks"))
    if dataset["schema_version"] != "1.0.0" or evaluation["schema_version"] != "1.0.0": raise ValueError("SCHEMA_VERSION_MISMATCH")
    if not isinstance(dataset["records"], list) or not 2 <= len(dataset["records"]) <= 1024: raise ValueError("INVALID_DATASET_SIZE")
    if not isinstance(evaluation["tasks"], list) or not 1 <= len(evaluation["tasks"]) <= 64: raise ValueError("INVALID_EVALUATION_SIZE")
    families, codes, ids = {}, {}, set()
    for row in dataset["records"]:
        fields(row, ("id", "family", "split", "prompt", "answer", "license", "source_revision", "verified", "training_eligible", "skill_ids"), ("verification_report",))
        for key in ("id", "family"): identifier(row[key])
        if row["id"] in ids: raise ValueError("DUPLICATE_RECORD")
        ids.add(row["id"])
        if row["split"] not in {"train", "validation"}: raise ValueError("PROTECTED_DATA_REFUSED")
        if row["license"] not in LICENSES or row["verified"] is not True or row["training_eligible"] is not True:
            raise ValueError("DATA_NOT_TRAINING_ELIGIBLE")
        if not isinstance(row["source_revision"], str) or not row["source_revision"]: raise ValueError("PROVENANCE_REQUIRED")
        if not isinstance(row["skill_ids"], list) or not row["skill_ids"]: raise ValueError("SKILLS_REQUIRED")
        for skill in row["skill_ids"]: skill_identifier(skill)
        for key in ("prompt", "answer"):
            if not isinstance(row[key], str) or not 1 <= len(row[key]) <= 8192: raise ValueError("INVALID_RECORD_TEXT")
            if re.search(r"(?i)(BEGIN .*PRIVATE KEY|ak_athena_|(?:api_key|password|access_token)\s*[:=]\s*['\"]?\w{8})", row[key]):
                raise ValueError("POSSIBLE_SECRET_REFUSED")
        if require_reports:
            from .contracts import beneath
            from codejudge.reporting import validate_report
            report = read(beneath(dataset_path.parent, row.get("verification_report", "MISSING")))
            validate_report(report)
            if (report["status"] != "completed" or not report["test_results"] or
                any(t["run"]["verdict"] != "accepted" for t in report["test_results"]) or
                report["source_hash"] != hashlib.sha256(row["answer"].encode()).hexdigest()):
                raise ValueError("INDEPENDENT_VERIFICATION_REQUIRED")
        family, code = row["family"], code_hash(row["answer"])
        if family in families and families[family] != row["split"] or code in codes:
            raise ValueError("DATA_LEAKAGE_OR_DUPLICATE")
        families[family], codes[code] = row["split"], row["split"]
    if set(families.values()) != {"train", "validation"}: raise ValueError("TRAIN_VALIDATION_REQUIRED")
    eval_ids = set()
    from codejudge.judging import ProblemSpec
    for task in evaluation["tasks"]:
        fields(task, ("id", "family", "prompt", "skill_ids", "license", "problem"))
        identifier(task["id"]); identifier(task["family"])
        if task["id"] in eval_ids or task["family"] in families: raise ValueError("EVALUATION_LEAKAGE")
        eval_ids.add(task["id"])
        if task["license"] not in LICENSES: raise ValueError("EVALUATION_LICENSE_REQUIRED")
        if not isinstance(task["prompt"], str) or not 1 <= len(task["prompt"]) <= 8192: raise ValueError("INVALID_EVALUATION_PROMPT")
        if not isinstance(task["skill_ids"], list) or not task["skill_ids"]: raise ValueError("SKILLS_REQUIRED")
        for skill in task["skill_ids"]: skill_identifier(skill)
        ProblemSpec.from_dict(task["problem"])
    return {"hash": digest(dataset), "evaluation_hash": digest(evaluation),
            "train_count": sum(r["split"] == "train" for r in dataset["records"]),
            "validation_count": sum(r["split"] == "validation" for r in dataset["records"]),
            "evaluation_count": len(evaluation["tasks"]), "skill_ids": sorted({s for r in dataset["records"] for s in r["skill_ids"]})}, dataset
