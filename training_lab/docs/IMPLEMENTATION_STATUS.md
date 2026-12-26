# Training Lab implementation status

Implemented: native additive RmlUi workspace; authenticated C++ gateway bridge;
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

Verified on this macOS host: native CMake build; 20 Training Lab CPU/contract tests;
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

Pending scope: QLoRA, conventional matched control, retention benchmark, separate
sealed final-test service, cross-run contamination registry, resumed optimizer
after process exit, hard CPU trainer RAM quota, public/multi-tenant deployment,
crawler acquisition and NNM. Skill Gap and Impression algorithms remain owned by
the existing research modules. No replacement mathematical scoring is added.

Run the reproducible checks in [the runbook](../../DEMO_RUNBOOK.md). The full
`local_peft` command path is implemented but cannot be reported operational until
an approved local model, ML environment and verified isolated runner complete it
on the target PC.

A recorded real CPU fixture smoke artifact is stored in
[fixture-smoke-v1.json](../experiments/fixture-smoke-v1.json), including metrics,
versions and source hashes. An owned fixture workspace was also prepared at
`.athena/lab-workspace` on this development host. No service is left running.
