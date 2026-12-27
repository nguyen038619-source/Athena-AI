# Train ATHENA on this PC

You are the agent on the owner's Windows PC (Ryzen 9 7900X, 32 GB RAM, RTX 3060 Ti 8 GB).
Do the steps in order. This file is temporary: the last step tells you when to delete it.

**What gets trained:** first the controller (the training agent, which decides how to
train), then the student (a small coding model) twice: once with the controller choosing
the settings and once with a fixed plan, so the two can be compared. Last, a small
compiler network is trained on the ATHENA student. It reads the student's internal state
plus the compile tool's report and decides whether to repair a draft once.

**Not tested before you:** the Mac this was written on has no GPU, Docker or PyTorch.
The session logic passed on test fixtures only. Step 4 is the first real check.

## Rules

- Ask the owner once before step 2 (installs and downloads) and once before step 5 (training).
- Never read or print `.env` files. Never open or train on `evaluation/`: it holds the sealed tests.
- Never edit scores, results, limits or safety checks to make a step pass.
- If the same step fails twice, stop and show the owner the exact error.

## 1. Set up WSL2

Use Ubuntu in WSL2, not plain Windows: the Docker judge and GPU path expect Linux.
Docker Desktop must be running with WSL integration on for that Ubuntu.
In Ubuntu, both of these must work:

```bash
nvidia-smi
```

```bash
docker info
```

Clone the repo inside the Linux home folder (not `/mnt/c`), and run everything below from it.
Already cloned? Run `git pull` first: earlier versions had training bugs.

## 2. Install and download (ask the owner first)

Several GB in total. Needs Python 3.11 or 3.12 (Ubuntu 24.04 has 3.12). If creating the
environment fails, install the missing Ubuntu package and retry:

```bash
sudo apt install -y python3-venv
```

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -r training_lab/requirements-ml.txt
```

```bash
docker pull python:3.12-slim
```

Models: `Qwen/Qwen2.5-1.5B-Instruct` (controller) and `Qwen/Qwen2.5-Coder-0.5B-Instruct`
(student). Confirm on each Hugging Face page that the license is Apache-2.0. If it is not, stop.
This downloads both and records the exact revision:

```bash
python - <<'PY'
from pathlib import Path
from huggingface_hub import HfApi, snapshot_download
for name, repo in (("controller-base", "Qwen/Qwen2.5-1.5B-Instruct"), ("student-base", "Qwen/Qwen2.5-Coder-0.5B-Instruct")):
    revision = HfApi().model_info(repo).sha
    folder = Path(".athena/pc/models")/name
    snapshot_download(repo, revision=revision, local_dir=folder, allow_patterns=["*.json", "*.safetensors", "*.txt", "LICENSE"])
    (folder/"PROVENANCE.txt").write_text("https://huggingface.co/"+repo+" revision "+revision+"\n")
    print(name, revision)
PY
```

## 3. Get the judge image ID

```bash
export ATHENA_IMAGE=$(docker image inspect --format '{{.Id}}' python:3.12-slim); echo $ATHENA_IMAGE
```

It must start with `sha256:`. Run it again in every new terminal.

## 4. Check everything (no real model is trained)

The first command trains a tiny random model for two steps to prove PyTorch, PEFT and the
GPU work together. It must say `OK` with **no** skipped tests.

```bash
python -m unittest training_lab.tests.test_pc_training training_lab.tests.test_training_skills
```

```bash
python -m training_lab pc-check --workspace .athena/pc --image $ATHENA_IMAGE
```

Continue only when the second one says `"status": "ready"`. Otherwise fix what `blockers` lists.

## 5. Train (ask the owner first)

Tell the owner what they are approving: a 2-step controller test, a 45-step controller
run, two student runs of up to 160 steps, a small compiler network, and one sealed test per student. Each run is
capped at 1 hour and 8 GB. Base models are never changed. The better-or-equal controller
is selected automatically. After a clear yes, close games and other GPU apps, stop the
PC from sleeping, and run:

```bash
python -m training_lab pc-train --workspace .athena/pc --image $ATHENA_IMAGE --confirm TRAIN
```

The first part runs 76 student answers in Docker, so it can take a few minutes with no output.

If it stops, fix the cause and run the same command again. Finished parts are kept.
A run that was interrupted halfway starts over.

| Error contains | Do this |
|---|---|
| `OUT_OF_MEMORY` | Close other GPU apps and rerun. If it repeats, stop and tell the owner. |
| `ISOLATION` or `DOCKER` | Start Docker Desktop, redo step 3, rerun. |
| `DATASET_NOT_TRAINABLE` | The notes name the rejected answers. Check Docker and rerun once: the unfinished data is set aside and rebuilt. If it repeats, stop and tell the owner. |
| `CONTROLLER_PLAN_INVALID` | Nothing to fix. The data-scientist rules direct that student instead and the page says so. Report it as a real result. Do not write the plan yourself. |
| `PREFLIGHT_BLOCKED` | Run `pc-check` again and fix what `blockers` lists. |
| `MEMORY_BUDGET_EXCEEDED` | Close other apps and rerun. If it repeats, stop and tell the owner. |
| `STEP_STOPPED_WITHOUT_RESULT`, `PC_TRAINING_STEP_FAILED` or `WORKER_FAILED` | Rerun once. If it repeats, stop and show the owner the exact error. |
| `Compiler network not measured` | The students are still valid. Rerun to retry only this part. |

## 6. Show the results

Open `.athena/pc/results/RESULTS.md` and show the owner the whole table in chat, including
failures and notes. Claim only what it says: the test sets are tiny (8 development and 3
sealed coding tasks), so one or two tasks of difference does not prove improvement.
Add a short summary to `conversation_vault/CURRENT.md`.

## 7. Delete this file, only after the results show

Delete it only when **all** of these are true:

1. `.athena/pc/results/results.json` says `"status": "complete"`.
2. `RESULTS.md` has real before and after scores for the controller and both students,
   with no `SYNTHETIC FIXTURE` label.
3. The owner has seen that table in chat.

`complete_except_sealed_test` means everything was trained and scored but a one-time sealed
test failed. Show the owner that, and delete this file only if they accept the result as final.

If any is false, **keep this file**. When all are true, delete this one file and nothing else.
Keep the models, trained adapters, `.athena/pc` and all results:

```bash
git rm docs/TRAIN_ON_PC.md && git commit -m "Remove PC training instructions after completed run"
```

Ask the owner before pushing that commit.
