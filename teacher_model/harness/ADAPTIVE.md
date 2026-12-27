# Adaptive teacher

The interactive launcher and training_lab teach use this policy by default. Pass --policy original to reproduce the original comparison. The underlying student, planning limits, and supported ML expression skills remain unchanged.

## Training and evaluation

The rank-32 teacher output adapter was refit from the frozen 7B base with 48 original examples and 96 additional synthetic examples. Adam updated 120,000 parameters in 570 steps on 3,628 answer tokens. The vocabulary includes frequent competing tokens observed on training prefixes.

| Policy | Explicit requests incl. unsupported | Choose by scores | Total |
| --- | ---: | ---: | ---: |
| Original | 12/16 | 2/8 | 14/24 |
| Refit alone | 16/16 | 2/8 | 18/24 |
| Refit and feedback detector | 16/16 | 8/8 | 24/24 |

Only the selected focus is scored. These are development results. The feedback component was designed after examining errors. The eight feedback cases vary scores across two prompt wordings. A separate check after design scored 12/12 across six direct and six feedback cases. Related synthetic prompts and repeated wordings limit generalization. This does not measure generated code correctness or hyperparameter quality.

A ridge classifier reads 4,096 unchanged logits at the focus decision. It learns whether the user delegated subject selection to measured scores. A raw score above 0.5 requests the arithmetic rule. This is not a probability. The rule uses exact fractions, ignores missing samples, balances a four-way tie and breaks partial ties alphabetically. It never overrides an unsupported response. The report saves the original model choice and detector score. The pinned tokenizer and bindings are required.

## Reproduction

From a scratch checkout, follow the parent README for the dependencies and set $teacher to the verified 7B model. These commands replace the experimental adapter and reports.

```powershell
$env:PYTHONPATH = (Resolve-Path CodeJudge/src).Path
python -m teacher_model.harness.collect collect $teacher original.npz
python -m teacher_model.harness.collect_v2 collect $teacher extra.npz
python -m teacher_model.harness.refit $teacher original.npz extra.npz
python -m teacher_model.harness.feedback $teacher original.npz extra.npz
python -m teacher_model.harness.evaluate_v2 $teacher policy
python -m teacher_model.harness.evaluate_v2 $teacher policy_v2
python -m teacher_model.harness.evaluate_v2 $teacher adaptive
python -m teacher_model.harness.audit_v2 $teacher
python -m unittest teacher_model.harness.test_feedback
```

## Student trial

The goal in adaptive_run/report.json asked the teacher to practice the weakest skill. With zero initial successes across all skills, round one balanced the curriculum and solved 2/12 evaluation tasks. Gradients and statistics then tied on development at 1/4. The alphabetical tie-break picked gradients. Round two solved 4/12 versus 3/12 for uniform training, with gradient tasks rising from 0/4 to 2/4 and classification dropping from 2/2 to 0/2. This single trial reused previous evaluation tasks. No student was promoted.
