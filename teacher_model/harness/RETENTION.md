# Retaining skills during training

Open docs/Athena-Training-Replay.html in a browser to inspect all saved optimizer steps. This is a recorded experiment. The default adaptive planner remains unchanged.

The teacher predicts which skill the user wants preserved. Its choices are gradients (A), errors (B), classification (C), statistics (D), or no explicit request (E). Each run fits a separate rank-four update to five output rows of frozen Qwen 7B. The objective is cross entropy over the five possible answers. Only the first answer token is supervised. The 14,356 trainable coefficients use full-batch Adam at 0.001 with seed 88.

| Lessons | Updates | Practice correct | 16 probes | 28 probes |
| --- | ---: | ---: | ---: | ---: |
| Original model | 0 | varies by set | 8 | 17 |
| 96 | 120 | 81 | 11 | 20 |
| 192 | 240 | 187 | 10 | 21 |
| 312 | 320 | 307 | 13 | 21 |

Later runs used earlier failures to guide lesson design. These small, templated sets are development checks. The adapter should be reviewed before acting on its predictions.

The student experiment used explicit classification protection, independently of teacher accuracy. Both branches continued the same rank-16 student checkpoint for 160 updates with the same batches and gradient focus. The protected branch added four times the KL divergence from the prior distribution on classification training positions. Drift in results.json is mean total variation on these positions. Standard training solved 4/12 tasks. Protection also solved 4/12, recovering one classification task while losing one statistics task. Neither branch was promoted.

## Reproduction

Use a scratch checkout with the parent README dependencies. The teacher and student variables point to the original GGUF files. Commands overwrite experiment outputs.

```powershell
$env:PYTHONPATH = (Resolve-Path CodeJudge/src).Path
python -m teacher_model.harness.replay_predict $teacher "Improve gradient calculations without losing classification skills."
python -m teacher_model.harness.replay_collect collect $teacher lessons.npz
python -m teacher_model.harness.replay_fit $teacher lessons.npz third
python -m teacher_model.harness.replay_audit $teacher
python -m teacher_model.harness.cache collect $student raw.npz
python -m teacher_model.harness.mine $student raw.npz hard.npz
python scripts/retention_report.py report.html
```

The final collector emits all 312 examples. The recorded fit combined separate captures of the first 192 and last 120. For earlier versions limit practice_plans to the first one or two generators and set the optimizer step count to 120 or 240. For the student experiment, supply the original adaptive_run/report.json and retention_run/guided.npz in the same scratch directory as guided.gguf exported from that NPZ. Run python -m teacher_model.harness.preserve with student path, hard.npz, scratch directory, and a new destination directory in that order.
