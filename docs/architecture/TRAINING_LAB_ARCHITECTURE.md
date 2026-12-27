# Training Lab architecture

The Training Lab service is driven by the `athena lab` CLI. The desktop app does not
use it; the app talks to the local MCP bridge. The CLI uses the existing `Client`, KeyForge authentication and C++ gateway. Existing research algorithms,
conversation behavior and research pages are preserved.

```text
athena lab / Python JSON client
  -> C++ gateway + KeyForge scopes
  -> authenticated loopback Python supervisor
  -> one trusted worker process at a time
       environment / teacher proposal / student train / clean reload / evaluate
  -> CodeJudge -> probed, resource-limited Docker Python runner
```

`training_lab/contracts.py` validates exact field sets, finite bounds and typed
plans. `storage.py` stores state and monotonic events in SQLite transactions.
`supervisor.py` owns the transition graph, approvals, budgets, serialization and
worker lifecycle. `runtime.py` contains the fixed training implementations;
`teacher.py` permits only local structured proposal inference. Generated code
is passed to CodeJudge, never executed as a host command.

The gateway uses `lab:read`, `lab:operate`, `lab:approve`, `lab:promote` and, for
model registration, `models:write`. Approval and promotion require their own
scope in addition to operation permission. Existing bootstrap administrators
gain the four new administrative provisioning capabilities when authenticated;
ordinary credentials retain their original grants. Internal service access
requires a separate random session token, supplied through environment only.
`python -m training_lab launch` passes that token privately to both processes.

All services bind to loopback. No CORS, downloads, cloud inference or paid API
fallback is enabled. Do not expose either local service through a public proxy.
One workspace supports one supervisor; a process lock rejects another owner.
The gateway's existing 60 requests/minute credential limit remains in force.

The operator sets four nonoverlapping roots: private state, authorized models,
approved data and protected evaluation. API paths are relative to the matching
root. Path traversal and symlinks are refused. Fingerprints pin original model
files and train/validation/evaluation snapshots. Model files remain in the model
root; training saves separate adapters. Only an allowlist of JSON artifacts is
readable through `/artifact/{name}`. Protected expected outputs are not exposed.

The SQLite event table is the append-only authority. `events.jsonl` and
`approvals.jsonl` are consistent exports, refreshed at run termination or report
export. Manifest and status artifacts use atomic replacement. Optimizer steps
write a new checkpoint directory and atomically update `last_good.json` before
removing the previous safe checkpoint. A cancelled partial final copy never
invalidates the last good checkpoint. A restart marks interrupted work failed;
cross-process optimizer continuation is not implemented.

The teacher and student occupy separate, serialized processes. A registered
local teacher receives only a plan template and permitted dataset metadata;
protected task contents and outcomes are withheld. It has no execution tools,
network acquisition or ability to change the evaluator. Invalid JSON or plans
stop the experiment. With no teacher, the proposed plan is explicitly
`manual_fixed_plan`. No fallback is described as ATHENA-directed learning.

The knowledge bridge imports the existing `athena_knowledge` public contracts.
It opens the configured ledger read-only and queries a private backup through
`KnowledgeRuntime.profile` and `get_impression`. It neither updates research
state nor invents capability evidence. The hardware bridge validates an actual
export through the existing hardware contract. Missing ledgers, snapshots and
crawler are reported unavailable. NNM remains untouched.

The Docker adapter is Python-only and requires an already installed immutable
image ID. It probes UID, read-only root, disabled privileges, seccomp, network
routes and cgroup memory/process limits. Candidate execution has no evaluator,
credentials or daemon socket mount; only its source directory is mounted
read-only. CPU, memory, process, output and wall-clock bounds apply, and the
supervisor removes job-labeled containers after worker termination. Capability
remains false if probing fails. Container isolation relies on the operator's
trusted daemon/kernel and provisioned image; it is not a VM security claim.
This adapter has not been exercised against Docker on this development host.

Current limitations and measured verification are recorded in
[training_lab/docs/IMPLEMENTATION_STATUS.md](../../training_lab/docs/IMPLEMENTATION_STATUS.md).
