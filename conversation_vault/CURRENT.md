# ATHENA current handoff

Updated: 2026-12-26 (Asia/Saigon). Read this before resuming work.

## Immediate goal

The owner's revised README is now the architecture reference: ATHENA is a
separate AI engineering controller training a coding student, with external
GitHub research and independent engineering branches, plus distinct student and
controller learning loops. Read `docs/architecture/RECONCILIATION.md` first.
The coordinator completed its solo existing-code audit/fix gate before assigning
missing work. Three worker branches will have disjoint ownership; the coordinator
owns shared supervisor/UI/gateway integration, review and verification. Another
chat handles cloud setup; do not duplicate it or assume GPU availability.

## Implemented and verified

- Existing C++20/RmlUi desktop, CLI, gateway and KeyForge remain intact.
- Training Lab connects the native UI to authenticated gateway routes and a
  Python supervisor, with bounded plans, approval, events, pause/stop, artifacts
  and report export. Read `DEMO_RUNBOOK.md`, `TRAINING_LAB_ARCHITECTURE.md`,
  `TRAINING_LAB_PC_SETUP.md`, `EXPERIMENT_PROTOCOL.md` and
  `training_lab/docs/IMPLEMENTATION_STATUS.md` for exact scope.
- Verified in the Training Lab chat: native build and UI integration; nine CTest
  suites; 33 lab tests after the architecture audit; 47 knowledge tests; 73 CodeJudge tests. A labeled CPU
  character fixture performed eight optimizer steps and a clean adapter reload.
  This is not a trained pretrained coding model or a coding benchmark.
- Impression/Skill Gap are existing statistical engines under
  `backend/knowledge_base`; their algorithms must be preserved. The other
  implementation chat reported 540 synthetic statistical runs. NNM is pending.

## Blockers and next actions

- The solo audit fixes complete evaluation pairing, snapshot pinning, conclusive
  promotion, objective propagation, role availability and durable immutable history.
  The two research branches, feedback integration and promoted-student continuation
  are assigned as missing work; they are not yet complete.
- Real pretrained coding-model training, CUDA/Windows compatibility, local
  teacher proposal quality and Docker-isolated evaluation are unverified here.
  No improved coding-model checkpoint is available from this work yet.
- Use an authorized local/cloud student checkpoint, reviewed licensed and
  independently verified training data, and a verified isolated runner. Approve
  the exact bounded plan before training. Save loadable artifacts and measure
  held-out development performance; report regressions and null results honestly.
- Do not fabricate metrics, substitute static analysis for passing tests,
  auto-promote a candidate, overwrite base weights or silently buy cloud compute.

## Standing preferences and continuity

- Preserve the existing UI and the other chat's work. No heavyweight local model
  downloads, dependency installs or training on this laptop without agreement.
- Keep prompt/reference files in their original locations. Never archive hidden
  reasoning, credentials or `.env` contents. Conversation attachments stay references.
- Maintain this compact vault daily and after substantive work. Private daily
  transcripts/progress and monthly archives remain Git-ignored; this sanitized
  handoff can travel with the repository. Do not assume another agent has this
  chat's full context. Read `CLAUDE.md` and the vault guide on session start.
- Project code and sanitized vault documentation were committed and pushed to
  `origin/main` as `dc5db18`; the cloud chat can pull that revision. Private raw
  transcripts and work records remain local and Git-ignored.
- Daily vault maintenance is scheduled at 23:00 local time on this device.
  It needs the app/computer available; it is not a cloud synchronization job.
