# Lab-owned evidence feedback

`training_lab.feedback.FeedbackBridge` connects development evaluation outcomes
to the existing `athena_knowledge.KnowledgeRuntime` public API. No Impression or
Skill Gap policy, equation, prior, likelihood or eligibility rule is replaced.
All forecasts, posterior profiles, impression records and replay results come
from those existing engines. The adapter adds orchestration and provenance only.

## Ownership and API

```python
bridge = FeedbackBridge(supervisor_state_root)
ticket = bridge.precommit(
    run_id=run_id, branch="baseline", model_id=registered_student_id,
    checkpoint_id=immutable_base_fingerprint, role="student",
    tasks=development_evaluation["tasks"], mode="empirical",
    protocol_id="paired-greedy-v1", reference_id="development-v1")
# Run generation and the independent isolated judge only after precommit returns.
receipt = bridge.ingest(ticket["ticket_id"], worker_results,
                        isolation=worker_results.get("isolation"))
context = bridge.context(ticket["ticket_id"])
```

The bridge owns only `<supervisor_state_root>/feedback/knowledge.sqlite3` and
`feedback.sqlite3`. It accepts no external knowledge-ledger path, so the existing
read-only `--knowledge-ledger` contract is unaffected. Use one bridge instance
under the supervisor's existing process ownership lock. Calls on that instance
are serialized. SQLite event/ticket/receipt/experience history is immutable.

`branch` is baseline/candidate; `role` is student/controller; `mode` is
synthetic/empirical. The candidate uses the same stable student model ID and a
new checkpoint ID. Controller diagnostics have a separate role/config scope,
even if a caller reuses an identifier. Controller and student results are never
combined as independent observations.

Tasks accept the existing evaluation dictionaries but retain only task ID,
family/group, skill labels, split and versioned mapping metadata. Prompt,
problem tests, expected output and raw generated programs are not copied.
An absent split means development. Protected/final/test/training/unknown splits
are rejected before a forecast is committed. Synthetic tasks require synthetic
mode. Capability mappings are operator declarations, not inferred neural causes.

`precommit` commits the real engine predictions before starting the worker. Its
ticket and attempt/expectation IDs are stable. It does not accept retrospective
probabilities or invent predictions from outcomes. Repeated calls return the
original ticket. An active run that never reaches a judge can retain forecast-only
context without creating a fake model observation.

## Report boundary and replay

`ingest` accepts the current worker result shape: `tasks` rows with `task_id`,
`code`, `report`, `valid`, `passed`, and `metrics.fixture`. Task order must match
the ticket. The actual CodeJudge report schema and source hash are checked;
correctness booleans must agree with its verdicts. Synthetic mode requires the
fixture marker, and empirical mode refuses it. A missing report is unavailable
feedback, not permission to synthesize one from a score or boolean.

Empirical conclusive verdicts additionally require the trusted worker's actual
capability dictionary (or `IsolationCapability` dataclass): `available=True`, a
named runner, and all CodeJudge required isolation guarantees. This is a trusted
supervisor/worker attestation, not a cryptographic proof or a user-facing endpoint.
The caller must not fabricate it. This development host did not execute a real
isolated model program; the tests use explicitly labeled protocol fixtures.

Accepted finite tests yield one binary task observation; correctness failures
remain negative observations. Infrastructure errors and unavailable execution
remain null and cannot lower model capability. Repeated evidence, task families
and shared report content remain subject to the existing engine's dependence
rules. Reported raw sample counts are distinct from its effective observations.

Batch receipt times and result hashes are saved before evidence application.
Interrupted ingestion can resume with the same immutable evidence IDs and times.
Identical replay does not add observations; changed results for an existing
ticket are refused. Profile and impression context is selected by the ticket's
role/checkpoint scope, and no final-test outcomes enter that context.

## Controller experience is not controller training

After two observed student branches, call
`bridge.experience(run_id=..., controller_id=..., baseline_ticket_id=...,
candidate_ticket_id=..., plan_id=...)`. The caller supplies the actual registered
controller, not an AI coding assistant or an invented controller for a manual
fixed plan. Comparable development outcomes produce descriptive delta metadata;
incomplete evaluation produces a null delta. Both failure and regression remain
in the underlying evidence. Every experience is `training_eligible=False`,
`human_review_required`, `causal_claim=False`, and `neural_weight_update=False`.
No held-out answers are exported as positive training examples and no weights
are modified. A separate reviewed training/evaluation/promotion workflow remains
required for controller learning.

Verified CPU command: `python3 -m unittest training_lab.tests.test_feedback -q`
(13 tests). Real pretrained-model inference, GPU training and Docker execution
are not asserted by these contract tests.
