"""Versioned boundary adapters. No source execution, crawler, inference or neural training."""
from dataclasses import asdict, replace
import json
from .contracts import Evidence, Scope, Task, VERSION, canonical, digest, now


def validate_codejudge(report):
    try:
        from codejudge.reporting import validate_report
    except ImportError as error:
        raise ValueError("CODEJUDGE_DEPENDENCY_UNAVAILABLE") from error
    validate_report(report)
    return report


def from_codejudge(report, scope, task, attempt_id, *, observed_at=None, received_at=None, source_ref="codejudge-local", training_export_eligible=False, license_status="unknown", fixture=False):
    validate_codejudge(report)
    if scope.mode != ("synthetic" if fixture else "empirical"): raise ValueError("CODEJUDGE_ADAPTER_MODE_MISMATCH")
    verdicts = [item["run"]["verdict"] for item in report["test_results"]]
    conclusive = {"accepted", "wrong_answer", "compile_failure", "runtime_error", "timeout", "memory_limit", "output_limit"}
    known = bool(verdicts) and all(v in conclusive for v in verdicts) and report["status"] in {"completed", "failed"}
    if known and ((report["status"] == "completed") != all(v == "accepted" for v in verdicts)):
        known = False
    if known:
        failure = next((v for v in verdicts if v != "accepted"), "accepted")
        status = "compile_error" if failure == "compile_failure" else failure
        outcome, verification = int(status == "accepted"), "verified"
    else:
        status = "infrastructure_error" if any(v == "infrastructure_error" for v in verdicts) else "unavailable"
        outcome, verification = None, "unknown"
    timestamp = observed_at or now()
    metadata = (("codejudge_schema", report["schema_version"]), ("report_hash", digest(report)),
                ("interpretation", "Task acceptance is a verified finite-test observation, not formal correctness." if known else "Static/unavailable evaluation does not establish student task acceptance."))
    return Evidence("codejudge-"+digest([report, asdict(scope), asdict(task), attempt_id])[:32], scope, task, attempt_id, outcome, status,
        timestamp, received_at or timestamp, source_type="codejudge_fixture" if fixture else "codejudge", source_ref=source_ref, content_hash=digest(report),
        verification_status=verification, provenance=metadata, complexity_claims_json=canonical(report["complexity_claims"]),
        training_export_eligible=training_export_eligible, license_status=license_status,
        evaluation_context_json=canonical({"protocol": report["policy_id"], "tool_versions": report["tool_versions"], "environment": report["environment"],
                                          "note": "Within-task tests aggregate into at most one task-acceptance observation."}))


def hardware_reference(snapshot):
    try:
        from hardware_palace import HardwareSnapshot
    except ImportError as error:
        raise ValueError("HARDWARE_DEPENDENCY_UNAVAILABLE") from error
    verified = HardwareSnapshot.from_dict(snapshot)
    data = verified.data
    return {"schema_version": VERSION, "hardware_snapshot_id": verified.snapshot_id, "inventory_hash": data["inventory_hash"], "synthetic": data["synthetic"],
            "collector_scope": "OS-visible collector environment; isolated judge equivalence is not established",
            "execution_limits": [node for node in data["nodes"] if node["kind"] == "execution_environment"]}


def source_observation(scope, task, source_ref, content_hash, *, license_status="unknown"):
    """Metadata about available source is not evidence of student proficiency."""
    timestamp = now()
    return Evidence("source-"+digest([source_ref, content_hash])[:32], scope, task, "source-only", None, "source_observation", timestamp, timestamp,
                    source_type="authorized_source_metadata", source_ref=source_ref, content_hash=content_hash,
                    verification_status="unknown", adaptation_eligible=False, license_status=license_status)


def future_model_contract(operation, payload=None):
    if operation not in {"inference", "training", "weights", "deployment", "crawler"}: raise ValueError("UNKNOWN_FUTURE_OPERATION")
    return {"schema_version": VERSION, "status": "unsupported", "operation": operation, "reason": "OUTSIDE_STATISTICAL_LEARNING_PHASE", "execution": "none"}
