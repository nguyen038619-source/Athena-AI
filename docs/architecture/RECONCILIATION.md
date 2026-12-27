# Architecture reconciliation and coordination

Reference: the owner-supplied revised ATHENA README and change-of-plan directive,
read from Downloads on 2026-12-26. The instruction file stays outside the repo.
The new architecture is the target; inspected implementation determines status.

## Solo audit before delegation

No agent is assigned work until the coordinator's existing-code corrections and
focused verification pass. Preserve the native UI, statistical policies,
CodeJudge contracts, immutable bases and fail-closed execution boundary.

| Existing module | Intended responsibility | Evidence available | Delta / minimal correction |
|---|---|---|---|
| Native UI, CLI, gateway, KeyForge | Authenticated objective, model and bounded controls | Existing CTest and native integration checks | Preserve layout; carry an explicit objective; report real component availability |
| `training_lab` registry/controller adapter | Distinct controller/student identities and typed plans | Local role checks and proposal validation | Normalize controller alias; retain legacy teacher API; reject unsupported controller updates |
| Supervisor and storage | Approved immutable experiment and durable evidence | Lifecycle, cancellation, hash and fixture tests | Enforce complete pairing, pinned evaluation input, eligible promotion and immutable event records |
| Local PEFT runtime | Real bounded student adapter optimization/reload | Actual CPU character-fixture updates only | GPU/pretrained-model path unverified; promoted-student continuation must not masquerade as supported |
| CodeJudge | Correctness before comparable efficiency | Static analysis suite; isolation returns unavailable here | Preserve algorithms; ensure benchmark cannot bypass correctness evidence |
| Hardware palace | Actual inventory, counters and limits | Native macOS checks; schema adapters | Existing Linux/Windows inventory remains unavailable; do not invent GPU capacity |
| Knowledge/Impression/Skill Gap | Independent statistical evidence and profiles | Existing ledger/replay suite and synthetic results | Read-only bridge works; actual experiment outcome ingestion and controller context are missing |
| GitHub research / independent engineering | Two candidates from a common contract with independent initial proposals | No implementation found | Missing feature; build typed bounded adapters after solo corrections |
| Separate controller fine tuning | Approved eligible experiences and held-out controller evaluation | No workflow implemented | Explicitly unavailable; no implicit weight updates from memory writes |
| RattleCP / NNM / exploration | Optional future research | No verified runtime found | Planned; keep off the demo critical path |

## Integration and branch ownership

Coordinator owns README/status, shared supervisor integration, UI/gateway/CLI,
acceptance tests and final review. Three isolated worker branches will be based
on the verified solo-audit commit. Workers must read README, CLAUDE.md and the
rolling vault handoff. No shared checkpoint or generated run directory is writable
by multiple workers. GPU/model downloads, paid compute and real training require
the owner's exact approved environment/data/plan; CPU tests remain labeled.

Work packages, assigned only after the solo acceptance gate:

1. Research contracts and two-branch comparison, in `training_lab/research/` only.
2. Existing knowledge-engine outcome bridge and lineage, in a dedicated adapter.
3. Model/checkpoint inspection and approved-student continuation runtime helpers.

Merge order: research contracts, evidence bridge, model helpers, then coordinator
wiring and full acceptance checks. Workers commit only owned files; the coordinator
reviews and cherry-picks into this branch. No automatic remote push or deployment.

## Solo acceptance gate — passed

The coordinator corrected complete task pairing and result denominators; pinned
evaluation snapshots before model loading; blocked inconclusive checkpoint
promotion; made event/model tables immutable; carried the user objective into
the proposal; normalized the controller role alias; corrected hardcoded
controller availability and missing-ledger handling; closed read-only ledger
connections; and enforced correctness evidence before runner benchmarks.
Unsupported promoted-student continuation now returns an explicit error rather
than consuming a malformed registry entry; that missing feature is delegated.

Actual verification after corrections: native CMake build passed; 33 lab
tests passed; 73 existing CodeJudge tests passed; 47 existing knowledge tests
passed; all nine CTest suites passed. A separate native integration attempt caught
an approval/export timing race; validation ordering and serialized exports were
corrected, and both the complete native UI flow and the added regression passed
before any worker was contacted.
The documented owned fixture commands were run: eight actual CPU optimizer
steps, 320 answer tokens, nonzero parameter change and clean reload. Independent
evaluation was not run for that fixture smoke; no pretrained/GPU result claimed.
