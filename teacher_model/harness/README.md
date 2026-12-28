# Prompt-driven Athena experiment

The [adaptive teacher](ADAPTIVE.md) is now the default. The original measurements below use --policy original.

Run from the Athena root with Python 3.12. Install the pinned packages in a fresh environment. `python -m training_lab get-teacher` downloads the teacher. Place the [7B teacher](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/main/qwen2.5-coder-7b-instruct-q4_k_m.gguf) and [0.5B student](https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct-GGUF/resolve/main/qwen2.5-coder-0.5b-instruct-q4_k_m.gguf) beside the root or in it. Both GGUF hashes are checked. The CodeJudge sources ship with Athena.

```powershell
python -m pip install -r teacher_model/requirements.txt --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
python -m teacher_model.harness.ask
```

Enter a goal such as “Teach the coding student how to compute gradient norms.” Choose plan to inspect a proposal, train to fit two student checkpoints, or twice to also review development results and fit another residual adapter. Each run writes a new directory under runs, including the goal as plain text. Keep private information out of prompts.

For scripted use, set $teacher and $student to the model paths. Omit --train and --second-pass for planning only.

```powershell
python -m training_lab teach --teacher $teacher --student $student --goal "Improve the student's Python coding for training models, especially gradient calculations and optimizer updates." --output runs/example --policy original --train --second-pass
```

## Improve in rounds

```powershell
python -m training_lab teach --teacher $teacher --student $student --goal "Improve the weakest skill." --output runs/improve --train --improve --rounds 4
```

`lessons.py` holds 178 practice exercises, 48 check exercises and 24 confirm exercises. They are owned, and screened by title and by output so that none matches a test task or another split. The right output is the owned reference expression, run by the bounded interpreter.

Each round, the teacher picks a lesson from the check scores and up to two versions are trained with different settings (`improve.py`). A version is kept only if it solves more check exercises and no skill solves fewer. A lesson that failed is replaced by the weakest open skill. The winner must then beat the base model on the confirm exercises, or the base model stays. The 12 test tasks are run once per version at the end, next to a control trained for the same number of planned steps without a focus.

The fit (`optimize.py`) counts every exercise equally, holds one in eight out, stops when their loss stops falling, protects skills that already work, and caps the adapter at rank 64. It also practices the student's own answers that pass every check.

This loop has been tested with a simulated student and tiny arrays, never with the real models. It is unproven until it runs on the owner's PC.

## Scope

This is a standalone local Training Lab CLI experiment. It uses the existing plan validator, CodeJudge static analysis and a limited numerical expression interpreter. It does not run generated Python, call the production supervisor, use sealed exams, or promote checkpoints. The 7B teacher chooses the topic, rank, learning rate and step count under a fixed grammar. It has no file or command access. The trainer is fixed NumPy code. Supported skills are gradients, errors, classification and statistics on numeric lists. It cannot train arbitrary user-provided datasets or networks. Inspect the choice before relying on it. The policy identified five of six example goals and mislabeled a regression loss prompt as statistics.

The teacher adapter has 119,168 coefficients trained on 48 synthetic planning examples for 190 Adam updates. The frozen coding student learns a low-rank change to its output layer on 216 examples derived from 36 formulas. The teacher-selected skill receives triple token sampling weight. The comparison uses uniform token sampling with identical budgets, seed and optimizer settings. Round two freezes round one and adds a new low-rank residual. The development preference uses solved tasks then individual cases and favors the first checkpoint on an exact tie.

## Results

Each full task requires 4,096 matching inputs. The same 12 evaluation prompts were used in earlier formula experiments. Inputs within tasks are correlated. The 64-token generation limit and expression-only parser penalize unfinished explanations. Base failure includes format failures. These are exploratory numbers.

| Seed | Guided | Uniform |
| --- | ---: | ---: |
| 4242 | 6 | 3 |
| 4243 | 4 | 3 |
| 4244 | 2 | 5 |

The base solved 0. The small average difference does not establish a reliable teacher advantage. In the two-round run the teacher chose gradients, rank 32, rate 0.001 and 320 steps twice. Round two scored 5/12 versus 4/12 uniform. Gradient tasks rose from 1/4 to 2/4 for guided training. Both guided rounds solved 5/12 development tasks, with round one passing more individual inputs. Neither was promoted.

See results/report.json, results/replications.json and the raw answers. The compact NPZ files contain output adapter matrices and vocabulary indices. To export the first student adapter locally use

```powershell
$env:PYTHONPATH = (Resolve-Path CodeJudge/src).Path
python -c "import numpy as np; from teacher_model.harness.student import export; export('guided.gguf',np.load('teacher_model/harness/results/guided.npz'))"
```

## Reproduce the teacher and repeat trials

Use a separate scratch checkout. These commands replace local experimental files. The second and third seeds retrain the student under the first plan. The teacher is not re-fit for each seed.

```powershell
$env:PYTHONPATH = (Resolve-Path CodeJudge/src).Path
python -m teacher_model.harness.collect collect $teacher policy-cache.npz
python -m teacher_model.skills.mine $teacher policy-cache.npz policy-hard.npz
python -m teacher_model.harness.fit policy-hard.npz policy
python -m teacher_model.harness.probe $teacher
python -m teacher_model.harness.repeat $student runs/example
```
