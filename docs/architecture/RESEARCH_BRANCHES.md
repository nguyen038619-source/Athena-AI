# Two research branches

`training_lab.research` implements strict requirements/candidate contracts,
approved local source snapshots, serial branch orchestration and evidence-gated
selection. It does not install or invoke a crawler, model, trainer or runner.
Existing controller, CodeJudge and supervisor adapters remain the execution
boundaries. This is an implemented Python subsystem, not a measured autonomous
research experiment.

## Public API

```python
from training_lab.research import (
    Requirement, ResearchBudget, CandidatePlan, ExternalBranch,
    OwnedSourceProvider, run_research, select_candidates,
)

report = run_research(
    requirement, budget, independent=reviewed_independent_callback,
    external=ExternalBranch(OwnedSourceProvider(approved_records), reviewed_refiner),
    cancel=cancel_event,
)
selection = select_candidates(
    requirement, report["candidates"],
    codejudge_reports=independent_code_reports,
    training_results=actual_student_checkpoint_results,
)
```

All dictionaries are validated by `from_dict`; unknown fields and unsupported
architecture mutations are refused. Callback functions and providers are
trusted operator code, never commands supplied by a controller. They must run
inside the supervisor's bounded worker when a hard timeout is needed: this
in-process API checks cancellation and elapsed budget before/after callbacks
and acquisition, and cannot preempt a blocking Python callback. Actual elapsed
time is recorded; no token counter is invented. Proposal training budgets are
declared bounds, not proof that training happened.

The independent callback receives JSON copies of only `requirement` and
`budget`. Its initial proposal finishes before Branch A acquires any source.
The external refiner then receives copies of the same fields plus `sources`.
There is no shared mutable context or A-to-B refinement. This establishes data
flow independence, not a claim that model pretraining contained no related code.

`Requirement` fields: `schema_version`, `requirement_id`, `objective`,
`skill_ids`, `evidence_ids`, `baseline_artifact`, `evaluation_protocol`,
`hardware_snapshot_id` (nullable) and `fixture`. Skill IDs retain the knowledge
engine's dotted taxonomy. Other identifiers remain opaque/path-safe.

`ResearchBudget` accepts `max_seconds` (30 by default), `max_candidates` (2),
`max_source_bytes` (131072), `max_steps` (8), `max_tokens` (8192), and
`max_memory_bytes` (6442450944). Unspecified fields receive these defaults;
finite type/range validation and hard ceilings apply.

`CandidatePlan` requires `schema_version`, `candidate_id`, `origin`
(`external_research`/`independent_engineering`), `intervention_type`,
`requirement_id`, `evidence_ids`, `source_ids`, `license`, `provenance`,
`baseline_artifact`, `language`, `code`, `configuration`, `expected_outcome`,
`resource_budget`, `verification_status: pending` and `fixture`. The controller
cannot mark its proposal verified. Software requires complete Python/C++ code
and an empty configuration. Training/model-parameter proposals require a bounded
reviewed hyperparameter dictionary and null code/language. No structural mutation
or arbitrary executable training implementation is accepted.

Approved source records require `source_id`, `repository`, `revision`, relative
`path`, `license`, `attribution`, `approved: true`, `training_eligible: true`,
`code` and `fixture`. Hashes are computed and checked. Unknown licenses, secrets,
path escapes, mismatched fixture modes and unresolved provenance are rejected.
The original source is retained separately from the candidate code. A missing
provider or empty snapshot stays unavailable; no live GitHub acquisition is
claimed. Live crawling needs a separately authorized provider integration.

## Independent evidence

`codejudge_reports[candidate_id]` is `{report, conditions}`. `report` is the
existing CodeJudge report schema. `conditions` contains `evaluation_hash`,
`hardware_snapshot_id`, `runner_id` and `fixture`. Source hash, language and
evaluation policy must match. Finite correctness tests must all pass before any
efficiency comparison. Reports with failures are retained as rejected; static
or unavailable execution remains uncertain.

Two software candidates need matching evaluation hashes, hardware/runner,
fixture mode, tool versions, environments, test IDs/checkers and metric methods.
Only supported observed wall/CPU seconds and peak-RSS bytes compare. Mismatched
units or methods are incomparable; missing counters remain unavailable. All
complexity claims are preserved, never converted into proofs or invented scores.
Trade-offs remain visible; only strict measured Pareto dominance proposes a
preferred candidate. Selection still requires operator approval.

For training/model-update candidates, `training_results[candidate_id]` requires
`schema_version`, `candidate_id`, `requirement_id`, `base_fingerprint`,
`data_access_id`, `dataset_hash`, `evaluation_protocol`, `task_ids`, `outcomes`
(booleans/null), `adapter_class`, `decoding_policy`, `training_tokens`,
`optimizer_steps`, `elapsed_seconds`, nullable `peak_memory_bytes`, and `fixture`.
The original base, available data pool, evaluation task order/protocol, adapter
class, decoding and actual token/step budgets must match. Actual dataset hashes,
times and memory differences are disclosed. Null outcomes remain inconclusive.
Code timing never substitutes for student checkpoint results.

Without two usable branch candidates there is no two-branch comparative result.
Passing finite tests is not universal correctness; a faster implementation does
not establish model improvement. Fixtures remain labeled throughout reports.

## Verification

```sh
python3 -m unittest training_lab.tests.test_research -v
```

These are owned protocol fixtures for validation, independence, cancellation,
provenance and selection. They execute no generated code and produce no real
GitHub, neural-training or coding-benchmark claim.
