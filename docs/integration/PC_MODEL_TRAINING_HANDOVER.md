# Future PC model and training handover

## Available now

The standalone engines run without a model. Impression implements exact integer-
shape Beta updates, precommitted Bernoulli forecasts, residual/Brier/log loss and
realized posterior KL. Skill Gap implements observed proportions/Wilson intervals,
reference-task posterior gaps, uncertainty decisions, qualitative diagnostics and
finite-outcome expected-information-per-cost assessment proposals. The experimental
grid implements anchored logistic difficulty and fair-bit contamination; discounting
is a separate optional generalized filter. See the mathematical design for equations.

The 15-observation demo is an actual durable statistical feedback loop with
synthetic responses. The frozen comparison contains 540 runs across ten held-out
seeds; all completed. Noise-aware information gain avoids noise-only assessments,
but wrong difficulty anchors degrade forecasts. These are synthetic estimator
results, not coding-model improvement. [Results](../research/EXPERIMENT_RESULTS.md)
include all policies, ablations, raw records and negative outcomes.

## Defaults and calibration

`Configuration` in `contracts.py` fixes Beta(2,2), grid size 201, minimum five
independent observations, .95 decision probability, maximum interval width .6
and optional discount .98. They are provisional. Construct a new immutable
configuration/ledger to change them; preserve old evidence/results. Before selecting
new values, define a development split, freeze evaluation seeds/tasks, calibrate
coverage and forecast scores, and compare against a matched baseline. Anchor and
noise estimates must come from independent declared evidence; do not tune them
to maximize held-out results. No research hyperparameters were tuned after the
recorded comparison. Runtime rejection-audit/forecast-lineage improvements after
the run do not change the four hash-recorded scientific policy sources.

## Connecting an authorized local student

1. Select a licensed local model and authorized checkpoint separately. Model
   installation/inference, machine setup and neural training are deferred work.
2. Freeze a task distribution, judge protocol, agent configuration and approved
   skill mappings. Keep development, adaptation and protected evaluation distinct.
3. Create an empirical scope containing the actual model/checkpoint and protocol
   versions. Register mappings; commit a prediction for each unique attempt before
   running it. A changed checkpoint always starts a separate capability scope.
4. Obtain genuinely isolated CodeJudge results. Normalize through the existing
   bridge; retain unavailable results as unavailable. Verify environment identity
   before using resource comparisons. Never make up measurements to fill fields.
5. Ingest evidence and query profiles/proposals. A human reviews assessments and
   any licensed metadata-only export. Proposals do not execute tools or training.

The student, its inference adapter, judge and future training controller remain
outside the two engines. No gateway rewiring is required to use the Python API.
No deployed service is supplied. Current native UI/gateway availability states
remain unchanged; explicit future integration work is needed to display profiles.

## What establishes downstream improvement

A separate approved experiment must train real candidate weights/adapters, preserve
an identical starting checkpoint and matched training/evaluation budgets, and
compare against a no-change control and simple data-selection baseline. Freeze
protected tasks before selection, track license/lineage, evaluate multiple seeds,
report uncertainty and negative effects/forgetting, and measure actual PC runtime
and memory. A changed posterior, lower synthetic Brier score or large KL cannot
substitute for this evidence. Synthetic intervention storage currently records a
delta and matched-control flag only; it learns no causal intervention policy.

## Verification and unresolved work

The knowledge suite has 47 offline tests covering analytical cases A–I, independent
CDF/KL checks, grid convergence, prequential timing, scopes, rollback/restart,
correction replay, protected ancestry, schemas, CLI and actual adapter invocation.
There were no failures in the final knowledge run. Python 3.11 compatibility and
Linux/Windows execution remain unverified. Continuous/censored likelihoods,
multiskill attribution, endogenous difficulty/reliability, controlled intervention
learning and hostile multi-tenant operation are deferred. See the limitations
document for scaling and numerical bounds.

No model weights were downloaded or changed; no neural training occurred. NNM,
inference, researcher-written neural files, protected evaluators, existing UI,
CodeJudge and hardware implementation were not modified. Earlier researcher-
reservation text is retained as history; the supplied v2 authorization applies
only to these two statistical mechanisms. Remote push, package publication and
deployment require separate authorization. User-provided prompts stayed outside
the repository; `CLAUDE.md` is preserved.
