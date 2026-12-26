# Hardware JSON contract 1.0.0

Schemas: schemas/hardware-snapshot.schema.json and
schemas/codejudge-context.schema.json (JSON Schema draft 2020-12). Native and
Python semantic validators additionally check graph references, containment
cycles, quantities and fingerprints. The dependency-free Python schema checker
implements the vocabulary used by these schemas, not arbitrary third-party schemas.

## Snapshot

Top-level fields are schema_version, snapshot_id, inventory_hash, os, collected_at,
collector_version, environment_type, synthetic, nodes, edges, coverage_warnings
and telemetry. Unknown fields are rejected. Basic scans leave telemetry empty.
Files are bounded to 8 MiB; environment-file paths/symlinks are refused.

Nodes carry snapshot-local id, kind, label, attributes, availability, source and
observed_at. The 13 kinds are host, socket, physical_core, logical_processor,
cache, numa_node, ram_pool, gpu_device, gpu_memory_pool, storage_device,
interconnect, process and execution_environment. IDs are ordinal/logical within
a snapshot; they are not persistent physical identity across different machines.

Each attribute is an observation:

```json
{
  "value": null,
  "unit": "bytes/s",
  "status": "unavailable",
  "reason": "NOT_MEASURED",
  "source": "inventory policy",
  "scope": "visible execution environment",
  "observed_at": "2000-01-01T00:00:00.000000Z"
}
```

Status is reported, measured, synthetic or unavailable. Known values have null
reason; null values require unavailable plus a nonempty reason. Units are bytes,
Hz, seconds, bytes/s, operations/s, percent, count or null for non-quantity data.
Bytes/count are integers. Quantities are finite/nonnegative; percentages are at
most 100. A real zero (e.g. a binary capability flag) is distinct from unavailable.
Inventory timestamps identify the collection batch; sampling/trial timestamps
identify the corresponding measurement, not a perfectly synchronized whole machine.

Edges carry id, source, destination, relation, optional capacity and latency
observations, explicit reasons when those are null, and evidence. Relations are
contains, shares_cache, attached_to, local_to, reachable_via, schedules_on and
allocates_from. Shares-cache ends at one cache node; allocation paths end at RAM
or GPU memory pools. This is a directed multigraph, not a physical wiring claim.
Distinct edge IDs can describe multiple relationships between the same resources.

## Validation and canonical identity

Reject duplicate node/edge IDs, dangling edges, invalid kind/relation/unit,
negative/fractional byte counts, missing provenance/reasons, invalid timestamps,
containment cycles, malformed references and inconsistent hashes. Snapshot
input loaders reject duplicate JSON object keys. Limits: 4,096 nodes,
32,768 edges and 512 inline telemetry samples.

Canonical inventory includes static metadata, sorted nodes/edges and sorted,
deduplicated coverage warnings. Remove snapshot_id, inventory_hash, collected_at,
telemetry and every observed_at before hashing. Encode values recursively with
type tags: ["object", map], ["array", list], ["string", value], ["boolean", value],
["null"], ["integer", decimal-string], ["float64", 16-hex-digit IEEE-754 bits].
Object keys sort lexically; JSON uses compact separators and unescaped Unicode.
This avoids cross-language floating formatting differences. The inventory_hash
is SHA-256 of those UTF-8 canonical bytes using established library APIs.

snapshot_id is `snapshot-` plus the first 24 hex characters of
SHA-256(inventory_hash + collected_at). Native and Python implementations check
these references identically. Telemetry changes do not change inventory identity;
snapshots collected at different times can share inventory_hash while having
different snapshot_id. These identifiers are content references, not signatures
or evidence that imported observations are trustworthy.

## Sharing, capacity and locality

A shared cache is a single node referenced by all reported sharing processors.
Unreported sharing returns null with CACHE_SHARING_NOT_EXPOSED. Cache descriptors
with unknown instance/class identity must not be summed into aggregate capacity.
Integrated GPUs reference the existing RAM pool instead of duplicating it as
dedicated VRAM. Metal's recommended working set is labeled as a recommendation,
not total VRAM. Root filesystem capacity is labeled logical, not SSD capacity.
OS-visible memory is not automatically the process allocation limit or physical
host capacity. Hardware/environment scope travels with every observation.
