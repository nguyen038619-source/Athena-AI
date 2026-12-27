# Master pre-training implementation pass

Scope: implement infrastructure, prepare/review datasets/configurations, and
exercise tools before the owner's model-training session. No production student
or specialist-controller fine tuning is authorized during this pass. Codex tool
trials are attributed to an external operator surrogate, not a trained ATHENA
model, and never automatically become training examples.

## Baseline and gaps

Baseline branch `coord/architecture-reconciliation`, commit `99aca88`: native
UI/gateway/CLI, 86 lab tests, research/provenance, feedback and immutable student
continuation already exist. The inexpensive baseline CTest run is recorded below.

| Responsibility | Existing path / baseline | Missing integration | Assigned minimal work |
|---|---|---|---|
| Controller/student registry and inference | `training_lab/model_artifacts.py`, `teacher.py`, `runtime.py` | Complete role metadata and explicit specialist workflow | Reuse registry/runtime; separate controller preparations/approvals/outputs |
| Dataset factory and QA | `training_lab/data.py` validates supplied student records | Controller corpus, role exports, token/mask QA, protected diagnostic splits | Worker: `datasets.py`, owned exercises, schemas/tests |
| Specialist fine tuning and evaluation | Student trainer only; controller experiences review-only | Preparation, explicit later execution, held-out engineering decisions | Worker: controller training/evaluation service; no production run |
| GitHub research and agent tools | Owned source provider and narrow proposal inference | Scoped real provider and bounded tool router | Worker: acquisition and explicit actor/tool session |
| Hardware/preflight | Native macOS graph and optional Torch environment | Unified no-training readiness and available-memory accounting | Coordinator: read-only preflight and readiness gates |
| CodeJudge | Static analysis, fail-closed Python Docker runner | Real bounded benchmark adapter; optional isolated C++ where toolchain exists | Coordinator: reuse runner and report unsupported capabilities |
| Protected final evaluation | Development evaluation and immutable hashes | One-shot sealed final review, excluded from feedback | Coordinator: explicit evaluator policy/receipts |
| Shared workflow/UI/API/CLI | Native Training Lab and supervisor | Dataset/controller/readiness/tools operations and manual test attribution | Coordinator: existing boundary only, no parallel application |
| Documentation and owner handoff | README and existing runbooks | Actual prepared counts, role templates, readiness report and final test evidence | Coordinator: consolidate requested handover documents |

## Ownership

Three continuing authorized worker assignments start from `99aca88` in fresh
isolated worktrees: `work/master-data`, `work/master-controller`, and
`work/master-agent-tools`. Workers own disjoint new modules/tests/docs; only the
controller worker touches `runtime.py`. The coordinator owns shared contracts,
supervisor, worker protocol, API/CLI/UI, readiness/evaluation/isolation, README
and final review. No writable checkpoints or generated run roots are shared.

No package/model downloads, cloud deployment, paid compute or third-party writes
are part of this implementation. CPU smoke artifacts and synthetic diagnostic
exercises must remain distinguishable from real model or coding benchmarks.

## Delivered

Codex implemented the three worker modules and the first coordinator pass. Claude Code
then integrated them on `coord/master-pipeline-pretraining`, wired the API, both CLIs
and one additive UI panel, and added controller promotion, the development suite, the
dry run and the target-PC templates.

Defects found by connecting the parts, all fixed. The PyTorch half of the truncation
fix is unexercised here because PyTorch is not installed; the rest has tests:

- The controller trainer rejected every real exported record (dotted skill IDs).
- Answers past the sequence limit were silently cut; now an error, with a 2,048 limit.
- Local controller sessions always failed an identity check.
- A tuned controller could not be selected afterwards, leaving that loop open.
- Disk accounting could fail a run if a file was renamed during the scan.
- Refused controller starts were reported as scheduled.

Known limits: GitHub reads need exact paths and their output is not passed to Branch A
automatically; the hardware graph is reported by readiness but plans are bounded by the
operator's budget, not by measured free memory; a promoted controller cannot yet be
fine-tuned again. Decision exercises use their own format; 24 added practice plans use
the live plan format, and 6 held-out plans check it before a tuned controller is used.
