# Hardware memory palace architecture

This package has no neural state, training controller, weight updates, Impression,
Skill Gap or model download. It is native inventory infrastructure with a portable
JSON boundary. Logical modules share a small public C++ header rather than empty
directories for each proposed subsystem.

```mermaid
flowchart LR
  OS[Allowlisted OS APIs] --> D[Discovery facts]
  F[Explicit synthetic backend] --> D
  D --> B[Graph construction]
  B --> V[Validation and canonical fingerprint]
  V --> S[Immutable snapshot reference]
  S --> Q[Read-only graph query]
  S --> E[JSON / DOT / SVG / HTML exports]
  Q --> C[Optional CodeJudge context]
  T[Explicit bounded counter sample] --> M[Separate measurements]
  P[Explicit native characterization] --> M
  M --> C
```

```mermaid
flowchart TD
  H[Visible host] --> SOC[Reported socket / count]
  SOC --> CORE[Core: only when a relationship is known]
  CORE --> LP[Logical processor]
  LP -->|shares_cache: only reported| CACHE[One shared cache node]
  H --> RAM[One system RAM pool]
  H --> GPU[GPU device]
  GPU -->|unified allocation path| RAM
  GPU -->|dedicated allocation path| VRAM[Separate dedicated GPU pool]
  H --> ENV[Execution environment]
  ENV --> PROC[Collector process]
  PROC -->|subject to limits| RAM
```

The second diagram shows possible typed relationships. macOS does not expose all
of them through this adapter: it emits count-derived core/logical ordinals and
cache descriptors without invented sibling, socket or cache membership edges.
Unknown physical host details remain unknown in VMs/restricted environments.

## Boundaries

- core/ owns resource/edge kinds, typed observations, validation, units,
  canonicalization, immutable Snapshot and graph queries/comparison.
- discovery/ gathers ResourceFact and RelationFact records. macOS uses allowlisted
  sysctl, uname, statfs, getrlimit and Metal APIs, without shell commands or scripts.
  The fixture backend is separate and unmistakably synthetic.
- telemetry/ samples system-visible CPU tick differences, collector RSS and an
  explicitly labeled available-memory estimate. Inventory scanning starts none
  of this work. Counters do not become per-function or candidate metrics.
- characterization/ runs only built-in, operator-owned, bounded loops with fixed
  maximum storage. It cannot execute arbitrary source or plugins.
- visualization/ computes a deterministic column layout and exports it offline.
  view_adapter exposes the same immutable inventory for a future read-only UI
  consumer; RmlUi resources/controllers are untouched.
- python/hardware_palace contains immutable contract wrappers and the optional
  CodeJudge context adapter. The native library never imports CodeJudge/ATHENA.
- cli/ serves both standalone athena-hardware and athena hardware. Hardware
  commands bypass gateway configuration/authentication entirely.

Native provider interfaces are HardwareSnapshotProvider, TelemetryProvider and
CharacterizationProvider. ResourceGraphQuery reads shared_ptr<const Snapshot>.
Python providers expose the same roles; snapshots/measurements store immutable
canonical JSON strings and return independent copies for inspection.

No library state stores credentials, hardware serials, usernames, MAC addresses,
hostnames or file contents. Discovery uses an allowlist and never queries those
identifiers. A CLI-only signal-safe flag handles Ctrl-C while library calls use
stop_token; there is no persistent sampling daemon or global inventory cache.

Coverage, availability and field provenance travel with every export. Static
inventory hashing excludes collection/observation times and all telemetry.
Measurements retain their own timestamps and scope and are associated by the
inventory fingerprint. No upload path or remote dependency exists.
