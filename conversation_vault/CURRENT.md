# ATHENA current handoff

Updated: 2026-12-28 (Asia/Saigon). Read this before resuming work.

## Architecture and owner priorities

README.md is the revised architecture reference: a separate ATHENA AI-engineering
controller trains a coding student; external source research and independent
engineering are complementary branches; student optimization and controller
experience/weight training are separate learning loops. Read CLAUDE.md and
`docs/architecture/RECONCILIATION.md` for the audit, ownership and exact status.
Keep the native UI (the main interface) and existing statistical mathematics. Another chat handles
cloud setup; do not duplicate that setup or assume a cloud coding host has a GPU.
The hackathon goal remains a saved real coding-model candidate, model card and
measured before/after evaluation, not invented improvement claims.

## What the owner asked for (condensed prompts, 2026-12-27)

1. Continue the master pre-training work and check the README matches the code.
2. Push it, then merge into `main`. Work from `main` now.
3. Free cloud options were considered, then dropped: train on the owner's Windows PC.
4. Make the pipeline around the model ready to act as a training agent, and put all
   PC instructions in one temporary file, `docs/TRAIN_ON_PC.md`. Delete that file only
   after training is done **and results show**.
5. Keep shared memory updated for every agent and model. The rule is the "Conversation
   vault" section of CLAUDE.md; agents that do not load CLAUDE.md must open it first.

Next: a PC agent follows `docs/TRAIN_ON_PC.md`, asking the owner before downloads and
before training. No real model has been trained yet. Raw chats are not on GitHub, so
this file is all the conversation memory a fresh clone has.

## Audit and parallel delivery

The coordinator audited/fixed existing code alone before contacting workers.
Solo fixes covered objective propagation, complete paired comparisons, pinned
evaluation input, inconclusive promotion, immutable history, role availability,
correctness-first benchmarking and durable export cleanup. Solo checks passed.
Three isolated worker branches then delivered research contracts/selection,
lab-owned knowledge feedback and immutable promoted-adapter continuation. They
were reviewed/cherry-picked; coordinator owns shared supervisor/UI/API/CLI wiring.

Merged to `main`: `coord/pc-training`. Owner decided on 2026-12-27 to train on the Windows PC,
not in the cloud. It fixes the real-model path (chat format, end token, code-fence handling,
container start-up time, controller plan choices, GPU memory) and adds `pc-check`/`pc-train`.
The PC agent follows `docs/TRAIN_ON_PC.md`, which is deleted only after real results show.

Also merged to `main`: `coord/master-pipeline-pretraining`. It finishes
the owner's master pre-training pass: dataset factory, separate controller
training/promotion, agent tools, readiness, sealed tests, dry run and PC configs.
Read `docs/architecture/MASTER_PIPELINE.md` (delivery, defects, limits) and
`docs/AFTERNOON_HANDOFF.md` (ordered owner steps). Its three `work/master-*`
worktrees are integrated; their remaining uncommitted files are already copied here.

Earlier integration branch: `coord/architecture-reconciliation`. Worker commits
integrated as `b5c3941`, `b5e4c9d`, `a1956bb`, `22155c6`; solo audit `78174f1`.
Final coordinator integration is local until explicitly published. Main's prior
published handoff commit is `5029878`; do not assume cloud already has this work.

## Verified and limited scope

- Earlier pass: 165 lab tests, 73 CodeJudge, 47 knowledge, four vault, native
  suites and desktop/gateway check passed on macOS. No torch, Docker or GPU here.
- Before that: native build; 86 integrated lab tests; existing 73 CodeJudge, 47 knowledge and
  four vault tests passed. All nine CTest suites and final native UI/API checks
  passed; exact scope is logged in the reconciliation.
- A tiny CPU character fixture actually updates/reloads adapters and can continue
  from an explicitly promoted parent. This is not pretrained coding-model training.
- Research genuinely schedules Branch B's initial callback before acquiring
  approved sources for A. Demo candidates are owned operator-provided fixtures;
  live GitHub acquisition and blind model independence are not claimed.
- Forecasts precede evaluation and actual report contracts update separate
  student/checkpoint profiles and impressions. Controller experiences remain
  review-only, training_eligible=false; no automatic controller weight update.
- Real controller inference and tuning, pretrained-student PEFT/CUDA, Docker
  execution, live GitHub reads, a completed matched control, a real sealed final
  test and coding improvement remain unverified. The owner starts real training. Read README's status table and the demo runbook.

## Standing constraints and next steps

Follow the PC training instructions on the target PC with explicitly
approved compute/model/data/plan for a real experiment. No paid compute, large
laptop downloads/training, base overwrite, evaluator manipulation, fictional
metrics, automatic promotion or third-party pushes. Keep source prompt files in
Downloads; attached files are references, not copied into the project.

Maintain this one rolling handoff plus compressed daily chat/work files. Raw
transcripts/progress/archives are Git-ignored and private; no hidden reasoning,
credentials, tool dumps or attachment bytes. Daily maintenance is scheduled at
23:00 on this device and requires the app/host available. It is not automatic
cloud memory transfer; other agents must read the checked-in handoff.

## Latest verification

Training-path repair (2026-12-27, after the PC session at `f4e4462`). A cold-read agent
and a final scan found faults that would have hurt the real run; all are fixed:
controller practice now uses the live planning format and is checked on held-out plans;
unfinished data is set aside and rebuilt; a failed sealed test is never shown as complete;
an unusable controller plan falls back to labelled data-scientist rules; stalled steps and
crashes stop with a results page; the judge asks for Docker's built-in seccomp profile;
Qwen's shipped repetition penalty is turned off for plans and code.

New at the owner's request: `training_lab/data_science.py` (analysis, planning guide,
practice plans, `analyze_experiment` tool) and `training_lab/tool_network.py` (a small
network joining the compile tool to the student's hidden state; one repair at most;
weights live beside the adapter and the student is unchanged).

Student data now has 64 train and 12 development examples (was 6 and 3), in
`training_lab/student_examples.py`, AI-assisted and kept apart from the test tasks. The
PC still judges each answer in Docker first. Student runs are up to 160 steps; the PC
configs use the `pc-v2` data name, so an older session retrains instead of mixing data.

Checks on macOS: 189 lab tests (one skipped: needs PyTorch), 73 CodeJudge, 47 knowledge,
four vault, all native CTest suites, dry run with zero optimizer steps. Not exercised:
real models, PyTorch, CUDA, real Docker, WSL2. `docs/status/TEST_RESULTS.md` records an earlier pass.

Direction (2026-12-28, owner's latest): the desktop app is one dark chat window with a bishop logo, saved chats
on the left, snow and a New Year countdown (the owner had the Christmas lights removed). It uses the MCP bridge only; the old pages are deleted. On 2026-12-28 the
owner had `ui-mcp-app` merged into `main`; the submitted version is `5f9261a`. `python3 tests/desktop_test.py build` clicks through it.
The trained model is a local file and needs no API key. Agents connect with `python3 -m training_lab mcp`
(`training_lab/mcp_bridge.py`); training there needs `--allow-training`. Not yet run with real models.
The home screen has six animated bishop panels (`ui/controllers/panels.cpp`), drawn from the recorded run. The chat agent has
nine tools (`training_lab/chat_tools.py`), called in Qwen2.5's own format (`training_lab/tool_use.py`). No weights were trained
for this. `python3 -m training_lab tool-eval --teacher FILE` scores the real teacher; it still has to run on the Windows PC.
Training from the app now runs `teach --train --improve` (`teacher_model/harness/improve.py`): up to four rounds, two tries each.
A version is kept only if it solves more check exercises and no skill drops, and it must then beat the base on unseen exercises.
Its real-model part (`StudentTools`) and the numeric fit have never run. Next: `teach --train --improve` on the Windows PC.
Every commit and push message is exactly `UI change` until the owner says stop.

Judge pass (2026-12-28): `python3 -m training_lab get-teacher` (`teacher_model/download.py`) downloads only the 7B teacher base from
its publisher at a pinned revision, resumes and checks its SHA-256. ATHENA's trained planning weights are already in the repo. The
owner wants no student download offered to judges. The app connects to the teacher by itself if the file is in the project folder.
Setup now uses `.venv`, because Homebrew Python refuses a plain `pip install`, and NumPy is pinned per Python version. C++ checking
is off by design (no isolation), and the app now says so. `python3 scripts/check_all.py --desktop` runs every offline check in
parallel: 24/24 groups passed on macOS. Not run: the full 4.7 GB download, the package install, `test_feedback.py` (needs NumPy) and real models.
The owner asked for the commit message `UI fix` on this commit.

Single teacher file (2026-12-28): at the owner's request, `python -m teacher_model.package BASE --try` merges `policy_v2.npz` into the 7B base
and writes `athena-teacher/` for Hugging Face. Tested only on a stand-in file. Next, on the Windows PC: run it, then the owner uploads
the folder and the README gets the link. The app still uses the base plus the adapter, not the merged file.

Two READMEs (2026-12-28, owner's request): `README.md` introduces the problem and the project; `readmeinstaller.md` holds every install step.
Keep install steps out of `README.md`. The owner asked for the commit message `UI fix` on this commit.

Repository tidy (2026-12-27): root guides and status notes moved to `docs/guides`, `docs/status`,
`docs/architecture` and `docs/research`; two pointer-only root pages were removed. Code folders did not
move. README has a new hook and repository map; the GitHub description is set.
