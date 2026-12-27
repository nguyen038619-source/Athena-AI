# Target-PC handoff: from readiness to a measured result

Everything up to your training approval is built. **No real model has been trained,
downloaded or evaluated.** Commands marked *(untested)* need the target PC: this Mac
has no PyTorch, Docker or GPU. Templates are in `training_lab/configs/`.

Rehearse first, anywhere (tested; fixtures only, stops at approval with 0 optimizer steps):

```sh
python3 -m training_lab dry-run --workspace .athena/dry-run
```

**Shortcut:** `python -m training_lab pc-train` runs steps 2-11 in one resumable session after a
typed `--confirm TRAIN`, without the native app. It promotes the tuned controller by itself if it
did not score worse. The manual steps below stay available.

| # | Step | Command | Status |
|---|---|---|---|
| 1 | Start services | `python3 -m training_lab launch --workspace WS --image sha256:IMAGE_ID` | Tested without `--image` |
| 1 | Readiness | `build/athena lab readiness --json` | Tested |
| 2 | Register both models | `build/athena lab register --config training_lab/configs/register-controller.json`, then `register-student.json` | Tested with fixtures |
| 3 | Build and verify datasets | `build/athena lab data-prepare --config training_lab/configs/data-prepare.json` | *(untested with Docker and a real tokenizer)* |
| 4 | Controller smoke, 2 steps | `lab controller-prepare --config training_lab/configs/controller-smoke.json`, `lab controller-approve STUDY --hash HASH`, `lab controller-start STUDY --hash HASH --execute` | *(untested on GPU)* |
| 5 | Controller fine-tune | Same three commands with `controller-study.json` | *(untested on GPU)* |
| 6 | Evaluate, then decide | `lab controller-evaluate STUDY`, `lab controller-status STUDY`, `lab controller-promote STUDY --hash ADAPTER_HASH` | Tested with fixtures |
| 7-9 | Student experiment | `lab create --config training_lab/configs/student-athena.json`, `lab start RUN`, `lab inspect RUN`, `lab approve RUN --plan-id ID --plan-hash HASH` | *(untested on GPU)* |
| 10 | Matched control | Same commands with `student-control.json` | *(untested on GPU)* |
| 11 | Sealed final test, once per checkpoint | `lab protected-register --config training_lab/configs/protected-register.json`, `lab final-evaluate RUN --protocol-id student-final-v2 --hash PROTOCOL_HASH --execute` | *(untested with Docker)* |
| 11 | Export | `lab report RUN --json` | Tested |

`WS` is a workspace holding `models/`, `data/`, `evaluation/` and `state/`. Put the
approved safetensors models in `WS/models/controller-base` and `WS/models/student-base`,
and replace both `provenance` values. `lab ...` is short for `build/athena lab ...`.

## Things that will bite

- **Docker is required.** Without a verified isolated runner the student dataset has 0
  eligible rows and no coding score can be produced. That is deliberate.
- **Dataset output is never overwritten.** To redo step 3 with different settings,
  change `name` in `data-prepare.json` and the matching paths in the other configs.
- **Raise steps only after the smoke run.** Read the peak GPU memory and seconds per
  step it recorded. The 45/160-step budgets are starting guesses, not measurements.
- **Using the tuned controller:** set `teacher_id` in `student-athena.json` to
  `promoted_STUDY`. A controller that scored worse than its base cannot be promoted.
- **Student sample budget:** 16 covers the 8 development tasks for both branches.
- The sealed test is one-shot per checkpoint and never feeds back into training.

## What you may claim afterwards

Only what the exported report contains: scores with denominators, steps, tokens, time
and hardware. The corpora are tiny (74 controller, at most 76 student records; 8
development and 3 sealed tasks), so differences of one or two tasks are not evidence of
general improvement. If the control was not run, say so.
