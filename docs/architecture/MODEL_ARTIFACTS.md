# Model inspection and promoted-student continuation

`training_lab/model_artifacts.py` supplies pure local helpers. Metadata inspection
does not import torch, infer a neural failure cause, acquire weights or execute
model code. Parameter counts and supported adapter modules remain null until a
real runtime inspection supplies evidence. Revision fields come only from actual
configuration metadata; the directory fingerprint pins all authorized files.

## Coordinator API

```python
inspect_model(path, *, expected_fingerprint=None) -> dict
resolve_student(store, model_id, model_root, *, state_root=None) -> dict
validate_adapter(path, hyperparameters, backend, *, alphabet=None) -> dict
```

`store` has the existing `model(id)` and `root` interface. `resolve_student`
accepts registered student bases or explicitly promoted candidate entries. It
returns `model_id`, `role`, `backend`, `base_model_id`, `base_path`,
`base_fingerprint`, `starting_adapter`, `starting_adapter_fingerprint`, `lineage`,
`hyperparameters`, `base_record` and `model_record`. The last two preserve
original license/provenance/path metadata and selected candidate identity.
Hyperparameters are null for a base and exact saved settings for a candidate.

Existing promoted entries are supported: `model_id`, `kind: candidate`,
`role: student`, `base_id`, `adapter` (inside the private state root),
`checkpoint` and `promoted_at`. `base_id` identifies the immediately previous
approved student, not necessarily the original pretrained base. The checkpoint's
`base_fingerprint` still pins the original unchanged weights. Parent checkpoints
also bind `starting_adapter_fingerprint` when continuation was used.

Every lineage node must be a student. Traversal rejects cycles/depth beyond 32,
missing explicit promotion, unknown backend, altered base/adapter fingerprints,
incorrect checkpoint/base/parent identity, missing artifacts, state/model path
escapes, symlinks, malformed fixture matrices, incompatible adapter rank/targets
and unsupported PEFT adapter configurations. The helper never registers or
promotes anything itself; it resolves the operator-approved registry only.

## Runtime jobs

The existing runtime accepts optional `starting_adapter` and
`starting_adapter_fingerprint`, plus optional `lineage`. Baseline inference loads
the approved starting adapter. Training initializes from that adapter and creates
a fresh optimizer and new output adapter; this is a new bounded intervention,
not optimizer-state resumption. Candidate inference/reload uses `load_adapter`
when supplied. New output/checkpoint directories cannot overlap original weights
or the approved parent adapter tree.

Fixture continuation checks matrix dimensions, alphabet and rank. PEFT
continuation requires a local LoRA causal-LM adapter with an exact requested rank
and target-module set, no rank/alpha patterns or extra saved modules, and a
present `adapter_model.safetensors`. It uses
`PeftModel.from_pretrained(..., is_trainable=True, local_files_only=True)` and
updates trainable adapter parameters only. Parent and original-base fingerprints
are rechecked before final artifact publication. The new checkpoint records its
parent adapter fingerprint and starting lineage. No merge or in-place parent
save occurs.

The coordinator must resolve the student again at create/preflight/job time,
map `base_path` to the runtime `base` field, and pass the two starting-adapter
fields. For continuation, the new approval envelope must retain compatible
rank/targets and tokenizer/sequence policy; fresh bounded optimizer steps and
learning rate may be approved separately. The resolver does not give a controller
authority to update its own checkpoint.

## Verified scope

Run `python3 -m unittest training_lab.tests.test_model_artifacts -q`.
Nine CPU tests cover actual fixture parent-to-child updates, reload, original and
parent immutability, baseline adapter loading, metadata unknowns, distinct roles,
explicit promotion, cyclic lineage, path/symlink refusal, missing/tampered
artifacts, rank/target rejection and parent/base overwrite prevention.

These are labeled synthetic character-model and contract fixtures. Optional
PyTorch/Transformers/PEFT packages, pretrained-model behavior, CUDA compatibility
and independent coding evaluation have not been exercised by this work. A dummy
PEFT config/file test checks validation only; it is never loaded as tensors or
presented as a real checkpoint.
