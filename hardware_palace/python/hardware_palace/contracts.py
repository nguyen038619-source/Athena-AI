"""JSON v1 validation, portable inventory fingerprint and read-only providers."""
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import subprocess
from typing import Protocol

UNITS = frozenset({None, "bytes", "Hz", "seconds", "bytes/s", "operations/s", "count", "percent"})
KINDS = frozenset({"host", "socket", "physical_core", "logical_processor", "cache", "numa_node", "ram_pool", "gpu_device", "gpu_memory_pool", "storage_device", "interconnect", "process", "execution_environment"})
RELATIONS = frozenset({"contains", "shares_cache", "attached_to", "local_to", "reachable_via", "schedules_on", "allocates_from"})


def read_json(path):
    p = Path(path)
    if any(n == ".env" or n.startswith(".env.") for n in (p.name, p.resolve().name)):
        raise ValueError("ENVIRONMENT_FILE_REFUSED")
    if not p.is_file():
        raise ValueError("JSON_NOT_REGULAR_FILE")
    with p.open("rb") as stream:
        raw = stream.read(8*1024*1024+1)
    if len(raw) > 8*1024*1024:
        raise ValueError("HARDWARE_JSON_TOO_LARGE")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("DUPLICATE_JSON_KEY")
            result[key] = value
        return result
    def invalid(_):
        raise ValueError("NONFINITE_JSON")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def strip_times(value):
    if isinstance(value, dict):
        return {k: strip_times(v) for k, v in value.items() if k != "observed_at"}
    if isinstance(value, list):
        return [strip_times(v) for v in value]
    return value


def tagged(value):
    if isinstance(value, dict):
        return ["object", {k: tagged(v) for k, v in value.items()}]
    if isinstance(value, list):
        return ["array", [tagged(v) for v in value]]
    if isinstance(value, str):
        return ["string", value]
    if value is None:
        return ["null"]
    if type(value) is bool:
        return ["boolean", value]
    if type(value) is int:
        return ["integer", str(value)]
    if type(value) is float and math.isfinite(value):
        return ["float64", struct.pack(">d", value).hex()]
    raise ValueError("INVALID_INVENTORY_VALUE")


def inventory_hash(data):
    value = strip_times({k: v for k, v in data.items() if k not in {"snapshot_id", "inventory_hash", "collected_at", "telemetry"}})
    for key in ("nodes", "edges"):
        value[key] = sorted(value[key], key=lambda item: item["id"])
    value["coverage_warnings"] = sorted(set(value["coverage_warnings"]))
    return hashlib.sha256(encoded(tagged(value)).encode()).hexdigest()


def observation(value):
    if not isinstance(value, dict) or set(value) != {"value", "unit", "status", "reason", "source", "observed_at", "scope"}:
        raise ValueError("INVALID_OBSERVATION")
    if value["unit"] not in UNITS or not all(isinstance(value[k], str) and value[k] for k in ("source", "scope", "observed_at")):
        raise ValueError("INVALID_UNIT_OR_PROVENANCE")
    if value["status"] not in {"reported", "measured", "synthetic", "unavailable"}:
        raise ValueError("INVALID_OBSERVATION_STATUS")
    if value["value"] is None:
        if value["status"] != "unavailable" or not isinstance(value["reason"], str) or not value["reason"]:
            raise ValueError("UNKNOWN_REQUIRES_REASON")
    elif value["status"] == "unavailable" or value["reason"] is not None:
        raise ValueError("CONTRADICTORY_OBSERVATION")
    elif value["unit"] is not None:
        v = value["value"]
        if type(v) not in {int, float} or not math.isfinite(v) or v < 0 or value["unit"] in {"bytes", "count"} and type(v) is not int or value["unit"] == "percent" and v > 100:
            raise ValueError("INVALID_TYPED_QUANTITY")


def validate_snapshot(data):
    from .schema import validate as validate_schema
    schema_path = Path(__file__).resolve().parents[2] / "schemas/hardware-snapshot.schema.json"
    validate_schema(data, json.loads(schema_path.read_text()))
    fields = {"schema_version", "snapshot_id", "inventory_hash", "os", "collected_at", "collector_version", "environment_type", "synthetic", "nodes", "edges", "coverage_warnings", "telemetry"}
    if not isinstance(data, dict) or set(data) != fields or data["schema_version"] != "1.0.0" or type(data["synthetic"]) is not bool:
        raise ValueError("HARDWARE_SCHEMA_MISMATCH")
    if any(not isinstance(data[k], str) or not data[k] for k in ("snapshot_id", "inventory_hash", "os", "collected_at", "collector_version", "environment_type")):
        raise ValueError("HARDWARE_METADATA_MISSING")
    if any(not isinstance(data[k], list) for k in ("nodes", "edges", "coverage_warnings", "telemetry")) or len(data["nodes"]) > 4096 or len(data["edges"]) > 32768:
        raise ValueError("HARDWARE_GRAPH_LIMIT")
    ids = set()
    for node in data["nodes"]:
        if set(node) != {"id", "kind", "label", "attributes", "availability", "source", "observed_at"} or not isinstance(node["id"], str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,128}", node["id"]) or node["id"] in ids or node["kind"] not in KINDS:
            raise ValueError("INVALID_OR_DUPLICATE_HARDWARE_NODE")
        if not isinstance(node["attributes"], dict) or any(k in node["attributes"] for k in ("serial_number", "username", "mac_address", "credentials", "password", "api_key")):
            raise ValueError("INVALID_OR_PRIVATE_ATTRIBUTES")
        ids.add(node["id"])
        for field in node["attributes"].values():
            observation(field)
    edge_ids, containment = set(), {}
    for edge in data["edges"]:
        if set(edge) != {"id", "source", "destination", "relation", "capacity", "capacity_reason", "latency", "latency_reason", "evidence"} or edge["id"] in edge_ids or edge["source"] not in ids or edge["destination"] not in ids or edge["relation"] not in RELATIONS or not edge["evidence"]:
            raise ValueError("INVALID_OR_DANGLING_HARDWARE_EDGE")
        edge_ids.add(edge["id"])
        for key, unit in (("capacity", "bytes/s"), ("latency", "seconds")):
            if edge[key] is None:
                if not isinstance(edge[key+"_reason"], str) or not edge[key+"_reason"]:
                    raise ValueError("UNKNOWN_EDGE_QUANTITY_REQUIRES_REASON")
            else:
                observation(edge[key])
                if edge[key]["unit"] != unit or edge[key+"_reason"] is not None:
                    raise ValueError("INVALID_EDGE_QUANTITY")
        if edge["relation"] == "contains":
            containment.setdefault(edge["source"], []).append(edge["destination"])
    # Iterative DFS keeps malformed deep snapshots out of the Python recursion stack.
    state = {}
    for node in ids:
        todo = [(node, False)]
        while todo:
            current, exiting = todo.pop()
            if exiting:
                state[current] = 2
            elif state.get(current) == 1:
                raise ValueError("CONTAINMENT_CYCLE")
            elif state.get(current) != 2:
                state[current] = 1
                todo.append((current, True))
                todo.extend((child, False) for child in containment.get(current, ()))
    if data["inventory_hash"] != inventory_hash(data):
        raise ValueError("HARDWARE_INVENTORY_HASH_MISMATCH")
    expected_id = "snapshot-"+hashlib.sha256((data["inventory_hash"]+data["collected_at"]).encode()).hexdigest()[:24]
    if data["snapshot_id"] != expected_id:
        raise ValueError("HARDWARE_SNAPSHOT_ID_MISMATCH")


@dataclass(frozen=True)
class HardwareSnapshot:
    _encoded: str

    @classmethod
    def from_dict(cls, data):
        try:
            validate_snapshot(data)
        except (KeyError, TypeError, IndexError, RecursionError) as error:
            raise ValueError("INVALID_HARDWARE_SNAPSHOT_SHAPE") from error
        return cls(encoded(data))

    @classmethod
    def from_path(cls, path):
        return cls.from_dict(read_json(path))

    @property
    def data(self):
        return json.loads(self._encoded)

    @property
    def snapshot_id(self):
        return self.data["snapshot_id"]


@dataclass(frozen=True)
class Measurements:
    _encoded: str

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or data.get("schema_version") != "1.0.0" or type(data.get("synthetic")) is not bool or data.get("status") not in {"completed", "cancelled", "unsupported"}:
            raise ValueError("INVALID_HARDWARE_MEASUREMENTS")
        for sample in data.get("samples", []):
            if not isinstance(sample, dict) or not isinstance(sample.get("metrics"), dict):
                raise ValueError("INVALID_TELEMETRY_SAMPLE")
            for metric in sample["metrics"].values():
                observation(metric)
                if data["synthetic"] and metric["status"] == "measured":
                    raise ValueError("SYNTHETIC_MEASUREMENT_REFUSED")
        if data["synthetic"] and any(m.get("status") == "measured" for m in data.get("metrics", [])):
            raise ValueError("SYNTHETIC_MEASUREMENT_REFUSED")
        return cls(encoded(data))

    @classmethod
    def from_path(cls, path):
        return cls.from_dict(read_json(path))

    @property
    def data(self):
        return json.loads(self._encoded)


class HardwareSnapshotProvider(Protocol):
    def snapshot(self) -> HardwareSnapshot: ...


class TelemetryProvider(Protocol):
    def sample(self, duration_seconds: float, interval_seconds: float) -> Measurements: ...


class CharacterizationProvider(Protocol):
    def characterize(self, budget_seconds: float, max_bytes: int, trials: int) -> Measurements: ...


@dataclass(frozen=True)
class NativeProvider:
    executable: str

    def _run(self, args):
        path = Path(self.executable)
        if not path.is_absolute() or not path.is_file():
            raise ValueError("EXPLICIT_NATIVE_COLLECTOR_PATH_REQUIRED")
        result = subprocess.run([str(path), *args, "--json"], capture_output=True, timeout=15,
            env={"PATH": "/usr/bin:/bin:/opt/homebrew/bin", "LANG": "C"})
        if len(result.stdout) > 8*1024*1024 or result.returncode not in {0, 4}:
            raise ValueError("HARDWARE_COLLECTOR_FAILED")
        return json.loads(result.stdout)

    def snapshot(self):
        return HardwareSnapshot.from_dict(self._run(["scan"]))

    def sample(self, duration_seconds=.2, interval_seconds=.05):
        return Measurements.from_dict(self._run(["sample", "--duration-seconds", str(duration_seconds), "--interval-seconds", str(interval_seconds)]))

    def characterize(self, budget_seconds=.3, max_bytes=4194304, trials=3):
        return Measurements.from_dict(self._run(["characterize", "--budget-seconds", str(budget_seconds), "--max-bytes", str(max_bytes), "--trials", str(trials)]))


@dataclass(frozen=True)
class ResourceGraphQuery:
    snapshot: HardwareSnapshot

    def inspect(self, node_id):
        for node in self.snapshot.data["nodes"]:
            if node["id"] == node_id:
                return node
        raise ValueError("NODE_NOT_FOUND")

    def cache_sharers(self, node_id):
        data = self.snapshot.data
        if self.inspect(node_id)["kind"] != "logical_processor":
            raise ValueError("LOGICAL_PROCESSOR_REQUIRED")
        caches = sorted({e["destination"] for e in data["edges"] if e["source"] == node_id and e["relation"] == "shares_cache"})
        return [{"cache_id": c, "logical_processors": sorted(e["source"] for e in data["edges"] if e["destination"] == c and e["relation"] == "shares_cache")} for c in caches] or None

    def accessible_memory(self, node_id):
        self.inspect(node_id)
        data, seen, pending = self.snapshot.data, {node_id}, [node_id]
        while pending:
            current = pending.pop()
            for edge in data["edges"]:
                if edge["source"] == current and edge["relation"] in {"allocates_from", "local_to", "reachable_via"} and edge["destination"] not in seen:
                    seen.add(edge["destination"])
                    pending.append(edge["destination"])
        return [n for n in data["nodes"] if n["id"] in seen and n["kind"] in {"ram_pool", "gpu_memory_pool"}] or None

    def backends(self):
        return [{"resource": n["id"], "backend": n["attributes"]["compute_backend"]} for n in self.snapshot.data["nodes"] if "compute_backend" in n["attributes"]]

    def environment_limits(self):
        return [n for n in self.snapshot.data["nodes"] if n["kind"] == "execution_environment"]
