# Athena coding experiment

These optional checkpoints specialize Qwen2.5-Coder-7B-Instruct Q4_K_M in writing Python expressions for ML calculations. Use the same base and environment as [the teacher](../README.md). The existing planning adapter and default pipeline are unchanged. This benchmark does not establish gains on training whole models.

## Use from the Athena root in PowerShell

```powershell
$env:PYTHONPATH = (Resolve-Path CodeJudge/src).Path
$base = "qwen2.5-coder-7b-instruct-q4_k_m.gguf"
python -m teacher_model.skills.select_answer $base teacher_model/skills/example.json
python -m teacher_model.skills.check
```

Input examples pair three equal-length nonempty numeric lists (targets x, predictions p, gradients g) with an expected output. Provide known answers from an independent reference. Inference tries the base first, then contrast.npz, then coding.npz. It removes code fences, checks expressions with CodeJudge and tests the examples using a limited arithmetic interpreter. It abstains if no answer passes. Never execute arbitrary model output. The runner expands weights to GGUF when needed. For contrast alone use `python -m teacher_model.skills.run $base ask "Python expression only. Compute the mean of list x."`.

## Measurements

| All 4,096 numerical inputs passed | Development | Fresh |
| --- | ---: | ---: |
| Original 7B | 7/12 | 4/12 |
| First coding adapter | 6/12 | 6/12 |
| Contrast adapter | 7/12 | 8/12 |
| Selector with two known examples | 11/12 | 9/12 |

The fresh prompts were generated after inspecting development errors. Each task uses the same deterministic input stream across models. The two examples used for selection are separate from scoring. Selection can cost three generations. One development and three fresh tasks received no answer. Unsupported syntax counts as failure. The limited interpreter approximates Python for these formulas, including treating generator arguments as lists. CodeJudge provides static findings only. Neither Docker nor sealed tests were used. Results concern closely related synthetic tasks. See fresh.json and development.json for scores. comparison.json is the earlier 64-input development diagnostic.

Training used 36 formula tasks with six naming variants apiece, 2,544 supervised tokens, ten epochs and 400 Adam steps per rank-32 adapter. Both adapt only the output projection. The first fits 115 vocabulary rows. The second includes frequent competing tokens mined from the top eight base scores at training positions, covering 499 rows and 130,656 trainable parameters. Restricted token losses use different vocabularies and are not directly comparable.

The separate 0.5B student repair gate grew from 313 to 122,081 parameters. It uses hidden states, compiler signals and CodeJudge features. Nine training families yielded 1,728 drafts and three validation families yielded 576. Syntax alone got 360 right. Static rules and the network tied at 576, so the new gate remains experimental. The mutations cover broken syntax, undefined names and missing output. This does not measure general algorithm repair.

## Reproduction

Work in a scratch checkout because these commands replace experiment files. Use the pinned Python packages from the parent folder. Keep model and feature files local.

```powershell
python -m teacher_model.skills.repair student.gguf
python -m teacher_model.skills.collect collect $base features.npz
python -m teacher_model.skills.fit features.npz coding
python -m teacher_model.skills.mine $base features.npz hard.npz
python -m teacher_model.skills.fit hard.npz contrast
python -m teacher_model.skills.run $base base
python -m teacher_model.skills.run $base candidate
python -m teacher_model.skills.run $base contrast
python -m teacher_model.skills.compare
python -m teacher_model.skills.trial $base
python -m teacher_model.skills.select_answer
```

The student file is Qwen2.5-Coder-0.5B-Instruct Q4_K_M linked from the parent README. To rescore saved generations without running inference, only the last command is needed.
