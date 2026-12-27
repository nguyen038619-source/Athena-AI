# Separate controller training preparation and later execution

This work prepares ATHENA's specialist-controller path; no production controller
or student fine tune was run. Owned character-model fixtures exercise actual
parameter updates and reload only. No pretrained weights, ML packages, paid
compute or cloud services were acquired.

## Narrow service API

```python
ControllerTrainingService(store, model_root, data_root, controller_state_root,
                          *, evaluation_root)
service.prepare({"controller_id": model_id, "dataset": relative_export,
                 "diagnostics": relative_protected_suite, "config": settings})
service.approve(study_id, {"preparation_hash": exact_hash})
service.start(study_id, {"preparation_hash": exact_hash}, execute=True)
service.status(study_id)       # inspect is an alias
service.events(study_id, after=0)
service.cancel(study_id)
service.evaluate(study_id)     # later bounded local base/candidate generation
service.evaluate(study_id, base_predictions, candidate_predictions)
```

The parent supervisor must hold its shared student/controller scheduling slot
around start and generated evaluation. The service also rejects overlapping jobs
within itself. Start runs trusted bounded child processes rather than optimizing
inside the service thread. The shared registry is read only: accepted base roles
are `teacher` or `controller`; student entries and promoted-student adapters are
refused. No operation automatically modifies a running controller or promotes a
new controller version.

Preparation is context-free and imports no torch/model runtime. It validates
role, exact known fields and numeric bounds, pinned local base fingerprint,
controller-only dataset export, family segregation and separately rooted
protected diagnostics. It stores immutable preparation, a canonical approval
hash, a runtime dataset snapshot, counts and a reviewable configuration. Missing
ML packages are recorded; CUDA/tokenizer compatibility remain unverified until
the owner's actual smoke. Dependencies can be installed later and preparation
repeated for a new reviewed study. No download fallback exists.

Controller settings reuse the existing trainer contract: bounded steps, tokens,
time, samples, disk, memory, seed, LoRA rank/targets and sequence policy. Optional
`micro_batch_size` (1–4), `gradient_accumulation_steps` (1–16), `save_every` and
`eval_every` (1–steps) default to 1. The controller dataset export is
`{"schema_version":"1.0.0","role":"controller","records":[...]}` with
existing prompt/answer/train-or-validation rows. Answers must contain structured
decision/action/evidence/budget/settings/rationale/unknown-outcome targets;
positive records require explicit verification/eligibility, source revision and
an allowed license. These attestations still require independent review in the
dataset factory. Protected records are never copied into training snapshots.

## Lifecycle and artifact boundary

```text
PREPARED -> APPROVED -> TRAINING -> CHECKPOINT_VALIDATION
  -> TRAINED_PENDING_EVALUATION -> EVALUATING -> COMPLETE
```

Explicit cancellation, failed and budget-exceeded outcomes retain artifacts.
Approval and explicit start are separate actions bound to the preparation hash.
Modified preparation, original base, dataset/snapshot, protected suite or candidate
adapter blocks subsequent execution. Output roots cannot overlap input model,
training-data or protected-evaluation roots. Study outputs are separate from
student runs: `preparation.json`, `approval.json`, `status.json`, `control.json`,
`data/controller-export.json`, `training/events.jsonl`, trusted `jobs/`,
`candidate/adapter`, safe checkpoints and `evaluation/comparison.json`.

Training and clean reload use separate processes with sanitized environment,
offline local model loading, wall/disk budgets, sampled resident memory and
cancellation/termination cleanup. The runtime saves a new safe checkpoint at
configured intervals and at the final step; previous last-good artifacts survive
failure/OOM. OOM messages are classified without storing raw dependency errors.
GPU allocator limits are reused; sampled RAM/disk limits are not hard OS quotas.
The time cap spans all children of each explicit training operation or evaluation
operation; evaluation has its own explicit invocation under the same envelope.

Runtime manifests record actual stored trainable/total parameters, optimizer
steps, consumed training tokens, controls, fingerprints, dependency versions and
initial `reload_verified: false`. The clean reload caller changes that marker only
after a verified new process load. Fixture counts describe stored rank factors;
the frozen zero base is a conceptual operator, not pretrained tensor storage.
Its answer-character token counter is explicitly distinct from real tokenizer
nonpadding prompt/answer counts. PEFT microbatches pad attention correctly and
mask prompt and padding labels; accumulation occurs before the optimizer update.
Token budgets are checked for the complete step before any update. Unscheduled
validation metrics are null, never repeated as fresh measurements.

## Independent controller diagnostics

`controller_evaluation.validate_suite`, `score_predictions`, `compare_controller`
and `model_prompt` define the protected contract. A suite has role `controller`,
split `protected_diagnostic`, and tasks with id/family/prompt, available evidence,
allowed actions, resource envelope, required evidence, expected decision and a
fixture marker. Families cannot overlap SFT train/development families.

Generated evaluation loads original and candidate in distinct processes using
the same generation policy, task order and caps. Model prompts allowlist the
objective, available evidence IDs, allowed actions and resource envelope;
`expected_decision` is withheld. The scenario text does list its required evidence IDs,
so citing evidence is the easy part of a task and the decision is the real test. Actual
input/generated token counts are recorded and bounded. Missing dependencies or
inference errors fail explicitly; expected answers are never substituted.

Deterministic scoring checks JSON/schema, allowed actions, actual evidence
references, required evidence use, adapter settings, bounded budgets, unknown
expected outcome and the protected expected decision. It reports attempted,
valid and passing counts with denominators. Missing/invalid outputs remain
failures in the denominator. Causal diagnosis quality and downstream outcome
effectiveness are unsupported/null. Supplied predictions are explicitly labeled
`supplied_predictions`; their scores are not a learned-model benchmark.
All fixture scores retain the fixture marker; no generalization, student gain or
automatic promotion is claimed. The coordinator layer adds the one-shot
sealed test and an explicit `controller-promote`, which refuses regressions.

## Actual checks

```sh
python3 -m unittest training_lab.tests.test_controller_training -q
```

Sixteen focused CPU tests passed, plus twelve existing artifact/runtime fixture
regressions. The optional PEFT/CUDA implementation has not
been exercised here. Target-PC model compatibility, actual GPU memory/throughput,
tokenizer QA with authorized checkpoints, approved source data and real controller
engineering effectiveness remain owner-run checks. The service's later start
entry point is implemented, but this master pass stops at pre-training readiness.
