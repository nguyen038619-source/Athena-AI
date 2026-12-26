# Knowledge-engine implementation status

## Delivered and exercised

| Component | Actual implementation |
|---|---|
| Impression | Integer Beta reference; finite anchored/noisy grid; separate optional discount; committed forecasts; Brier/log loss/surprise; realized posterior KL |
| Skill Gap | Three-skill versioned taxonomy; raw/Wilson baseline; Beta/grid profiles; target shortfall/probability; uncertainty/deficiency distinctions; diagnostic explanations |
| Assessment | Exact finite binary EIG/cost; seeded random and largest-uncertainty references; entropy baseline in comparisons; budget/approval/split/group guards |
| Evidence | Typed versioned metadata; scope isolation; dependence caps; corrections; protected ancestry/hash taint; license-aware metadata exports |
| Runtime | Append-only SQLite; atomic event/state/impression writes; idempotence/conflict checks; rejection audit; canonical hash checks; restart/replay |
| Interfaces | Independent Python APIs and JSON CLI; five schemas; 15-outcome synthetic durable demo |
| Integration | Real CodeJudge report validation/static invocation and actual native hardware scan; unavailable execution remains unavailable |
| Research | Frozen protocol; 540 completed synthetic runs; ten evaluation seeds; raw records, summaries, ablations, source hashes and scaling measurements |

## Validation

The knowledge suite passes 47 tests without network or external numerical
dependencies. It includes independent analytical checks and regression cases A–I,
2,000-observation grid stability, grouping/correction/taint/replay, transaction
rollback, real adapter boundaries, all five schemas and JSON CLI workflows.
All 540 registered comparison runs completed without numerical failure. Scientific
policy source hashes accompany the raw results. No unsuccessful run was removed.

Python 3.15.2/macOS arm64 is tested. Defaults target Python 3.11+ but a compatibility
matrix was not run. Existing repository checks are recorded in the root status.
The [README](README.md) commands were exercised on this machine using disposable
output locations outside the repository.

## Decisions and open boundaries

The revised v2 directive supersedes earlier reservations for Impression/Skill Gap
mathematics only. Existing NNM/inference/research code, UI, native CLI/gateway,
CodeJudge and hardware collector implementation remain untouched. No prompt file
was copied into Athena. No installation, model download, neural training, remote
push, package publication or deployment occurred.

Beta remains the operational clean-task reference. The grid is experimental when
independent difficulty/noise metadata exist. Wrong anchors demonstrably worsen
results, and assessment information gain does not uniformly minimize finite-sample
error. No claim of novelty or downstream coding-model improvement follows.

Continuous/censored likelihoods, multiskill causal attribution, learned difficulty/
reliability, semantic near-duplicate detection, intervention association learning,
neural training and autonomous tool execution are deferred. Synthetic intervention
recording stores a delta only. Native UI/gateway wiring is also deferred.

Read the [PC handover](../../docs/integration/PC_MODEL_TRAINING_HANDOVER.md),
[limitations](../../docs/research/LIMITATIONS_AND_FAILURE_CASES.md),
[evidence/replay contract](../../docs/architecture/EVIDENCE_AND_REPLAY.md) and
[all comparison results](../../docs/research/EXPERIMENT_RESULTS.md).
