# Training Lab implementation status

The native checks recorded below used the earlier desktop workspace, since replaced
by a chat window over the local MCP bridge.

Implemented: authenticated C++ gateway bridge;
scoped registration/operation/approval/promotion; native and Python JSON CLI;
immutable base registration; approved data snapshots; strict plan validation and
hash-bound approval; state machine; single-worker scheduling; pause/resume/stop;
safe step checkpoints; monotonic events/cursor polling; report/artifact export;
base/candidate generation, paired comparison and evidence/diff orchestration.

Implemented runtime adapters: optional local Transformers/PEFT training with
actual backward/optimizer code, answer masking, safetensors save and clean reload;
separate local teacher JSON proposal inference; CodeJudge Python Docker runner
with a fail-closed capability probe; read-only existing Skill Gap/Impression ledger
queries; existing hardware snapshot validation. These optional adapters require
the actual owner-provisioned models/dependencies/runner and target-machine checks.

Verified on this macOS host: native CMake build; 86 Training Lab CPU/contract tests (after architecture reconciliation);
real rank-factorized fixture training with 8 optimizer updates, 320 answer tokens,
nonzero adapter change and reload; real authenticated loopback gateway/native CLI
scaffold flow; native desktop creation, backend polling, proposal display,
event artifact links, evidence/report requests and stop controls. All nine
CTest suites passed, as did 47 existing knowledge-engine tests and 73 existing
CodeJudge tests. The full fixture orchestration test uses an explicitly mocked
evaluator; it is not an independent coding benchmark. A restricted-sandbox HTTP bind attempt
was blocked by the environment; the same tests passed with loopback permission.

Not verified here: real pretrained coding-model training; CUDA/Windows/WSL2 or
RTX 3060 Ti compatibility; PEFT package-version compatibility; local teacher
proposal quality; real Docker capability or generated-code execution; independent
before/after coding scores; measured neural improvement. Installed optional ML
dependencies are absent. Docker is absent. No coding benchmark or GPU run is
claimed. The fixture training test does not complete the full experiment path.

Since added: sealed final tests, controller training/promotion and scoped GitHub
reads (see `docs/architecture/MASTER_PIPELINE.md`).

Pending scope: QLoRA, a completed matched control, retention benchmark, cross-run contamination registry, resumed optimizer
after process exit, hard CPU trainer RAM quota, public/multi-tenant deployment,
live crawler acquisition and NNM. Skill Gap and Impression algorithms remain owned by
the existing research modules. No replacement mathematical scoring is added.

Run the reproducible checks in [the runbook](../../docs/guides/DEMO_RUNBOOK.md). The full
`local_peft` command path is implemented but cannot be reported operational until
an approved local model, ML environment and verified isolated runner complete it
on the target PC.

A recorded real CPU fixture smoke artifact is stored in
[fixture-smoke-v1.json](../experiments/fixture-smoke-v1.json), including metrics,
versions and source hashes. An owned fixture workspace was also prepared at
`.athena/lab-workspace` on this development host. No service is left running.

## Revised architecture reconciliation (2026-12-27)

The two research branch contracts, independent-first scheduling, approved local
source snapshots, evidence-gated selection, lab-owned knowledge feedback and
promoted-student continuation are now connected to the supervisor. Registry
metadata inspection uses actual local files and leaves unobserved counters null.
Both native/Python CLIs expose `research` and `feedback`; the additive UI panels
show branch provenance and separate student/controller experience records.

Tests distinguish real tiny CPU optimization from synthetic judge protocol
fixtures. No live GitHub crawler, real controller inference, pretrained model
training, Docker execution or GPU run is claimed. Training-strategy research
candidates remain unverified until actual matched checkpoint results are supplied.
Read `docs/architecture/RECONCILIATION.md` for ownership, commits and exact scope.
