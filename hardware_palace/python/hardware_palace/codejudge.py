"""Optional adapter: attach immutable hardware references without changing CodeJudge verdicts."""
from dataclasses import dataclass, replace
from .contracts import HardwareSnapshot, Measurements, ResourceGraphQuery, encoded


@dataclass(frozen=True)
class CodeJudgeHardwareContext:
    snapshot: HardwareSnapshot
    telemetry: Measurements | None = None
    characterization: Measurements | None = None

    def to_dict(self, report=None):
        data = self.snapshot.data
        for measurement in (self.telemetry, self.characterization):
            if measurement is not None:
                value = measurement.data
                same = value.get("inventory_hash") == data["inventory_hash"] if "inventory_hash" in value else value.get("snapshot_id") == data["snapshot_id"]
                if not same or value["synthetic"] != data["synthetic"]:
                    raise ValueError("HARDWARE_MEASUREMENT_CONTEXT_MISMATCH")
        hypotheses = [{"kind": "compute_vs_memory_sensitivity_unknown", "status": "hypothesis_only", "bottleneck_established": False,
            "assumptions": ["No candidate-specific hardware-counter or workload-reuse evidence is available; collector microbenchmarks are not runtime predictions."]}]
        for kind, assumption in (("possible_cache_pressure", "A relevant working-set/reuse estimate, known cache membership and workload-specific measurements are missing."),
                                 ("possible_transfer_overhead", "Program GPU use and transfer measurements are not established by a visible GPU or backend alone.")):
            hypotheses.append({"kind": kind, "status": "insufficient_evidence", "bottleneck_established": False, "assumptions": [assumption]})
        if report is not None:
            evidence = [f.rule_id for f in report.findings if f.rule_id in {"PY.REPEATED_ALLOCATION", "PY.REPEATED_COPY", "PY.REPEATED_SLICE", "CPP.REPEATED_ALLOCATION", "CPP.REPEATED_COPY"}]
            if evidence:
                hypotheses.append({"kind": "possible_allocation_pressure", "status": "hypothesis_only", "evidence": sorted(set(evidence)), "bottleneck_established": False,
                    "assumptions": ["Static allocation candidates do not establish execution frequency, live size, reuse, cache pressure or allocator cost."]})
        return {"schema_version": "1.0.0", "snapshot_id": data["snapshot_id"], "inventory_hash": data["inventory_hash"], "synthetic": data["synthetic"],
            "collector_environment": ResourceGraphQuery(self.snapshot).environment_limits(),
            "judge_environment": {"value": None, "reason": "ISOLATED_JUDGE_ENVIRONMENT_NOT_MEASURED"},
            "backends": ResourceGraphQuery(self.snapshot).backends(), "telemetry": self.telemetry.data if self.telemetry else None,
            "characterization": self.characterization.data if self.characterization else None, "resource_hypotheses": hypotheses}


def attach_to_report(report, context):
    data = context.to_dict(report)
    reserved = {"hardware_snapshot_id", "hardware_inventory_hash", "hardware_context"}
    return replace(report, environment=tuple(pair for pair in report.environment if pair[0] not in reserved) +
        (("hardware_snapshot_id", data["snapshot_id"]), ("hardware_inventory_hash", data["inventory_hash"]), ("hardware_context", encoded(data))),
        limitations=report.limitations + ("Hardware context describes the collector-visible environment; isolated judge access is unknown. Hypotheses are advisory; Big-O, correctness and resource verdicts are unchanged.",))
