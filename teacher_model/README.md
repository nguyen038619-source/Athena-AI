# Athena teacher · experimental Qwen 7B planning adapter

This folder contains trained weights and the code to reproduce them. Use the original [Qwen2.5-Coder-7B-Instruct Q4_K_M GGUF](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/main/qwen2.5-coder-7b-instruct-q4_k_m.gguf). Keep the file separate. The runner verifies its SHA-256. Follow the upstream model license.

## Run from the repository root

Use Python 3.12 in a fresh environment. On Windows the CPU wheel is available through the extra index below.

```powershell
python -m pip install -r teacher_model/requirements.txt --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
$base = "qwen2.5-coder-7b-instruct-q4_k_m.gguf"
python -m teacher_model.run $base propose teacher_model/example.json
```

The command expands planning.npz into planning.gguf, a llama.cpp LoRA adapter. It produces a proposal only. Provide trusted limits and measured analysis using the example schema. Invalid JSON, excess context, bad references, bounds violations and disagreements with the five-rule guide require review. Review rationale separately. The optional run.propose(model, job) bridge uses Training Lab's merge_choices. The default controller, approval workflow and student training remain unchanged.

## Make one shareable teacher file

On a PC that has the base model, this joins it with the default training policy (`harness/policy_v2.npz`) and writes the model, the adapter and a
model card to `athena-teacher/`. `--try` then loads both versions and checks that they choose the same plans.

```powershell
python -m teacher_model.package $base --try
```

It uploads nothing. It has been tested on a small stand-in file, not yet on the real model.

## Evidence and limits

| Development measure | Base | Candidate |
| --- | ---: | ---: |
| Valid generated plans | 3/4 | 4/4 |
| Match guide on skills, steps, rate and rank | 0/4 | 1/4 |
| Separate three-way decision accuracy | 7/10 | 4/10 |

See base.json and candidate.json for raw generations before the guide check. These small synthetic sets do not establish general improvement or student gains. No sealed evaluation or promotion. The decision head overfit (40/40 train) and is excluded from planning. An earlier 30-step decision trial scored 6/10. Development data was inspected during experimentation.

Planning uses a rank-16 update to the output projection only, with 58,896 trained coefficients. The transformer stays frozen. Twenty train plans supply 1,534 assistant tokens. Adam fits a restricted softmax over 97 training token IDs. Unseen vocabulary rows have zero update. Token metrics use correct prefixes and restricted logits, so prefer the free-generation results above. The decision experiment uses rank 2 on A/B/C scores from facts alone, trained on 40 scenarios. It cannot authorize training.

The separate compiler network uses [Qwen2.5-Coder-0.5B-Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct-GGUF/resolve/main/qwen2.5-coder-0.5b-instruct-q4_k_m.gguf) hidden states and compiler diagnostics. Eight hand-written arithmetic tasks yielded 87 training drafts. The network classified 22/22 variants of two new tasks vs 16/22 for syntax alone. Correlated variants are not independent tasks. The smoke test generated code without executing it. No student weight training or isolated correctness benchmark took place.

## Reproduce on CPU

These commands overwrite local experimental outputs. Use a scratch checkout. Keep feature caches out of Git. The pinned bindings use private batch APIs. CPU kernels may vary.

```powershell
python -m teacher_model.plans collect $base plans-cache.npz
python -m teacher_model.fit plans-cache.npz planning
python -m teacher_model.run $base base
python -m teacher_model.run $base candidate
python -m teacher_model.teacher collect $base facts-cache.npz
python -m teacher_model.fit facts-cache.npz decision
python -m teacher_model.compiler qwen2.5-coder-0.5b-instruct-q4_k_m.gguf
```

The packaged planning.npz SHA-256 is b78270b8b50a3817db370770ffc943a825ef888571d96998806487f32fe0ef16. The adapter uses the [low-rank adaptation method](https://arxiv.org/abs/2106.09685) with a task-specific output vocabulary. The train-only vocabulary follows [split hygiene guidance](https://scikit-learn.org/stable/common_pitfalls.html).
