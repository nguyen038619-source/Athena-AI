# Statistical learning engines: mathematical design v1

## Authorization and scope decision

The supplied v2 directive authorizes implementation of Impression and Skill Gap
mathematics, superseding the earlier reservation of these mechanisms. It does
not authorize neural models/training, NNM, weight downloads, inference changes,
frontend replacement, remote publication or autonomous interventions. Existing
CodeJudge/hardware interfaces are usable; there is no existing knowledge runtime.
Implement a separate Python 3.11+ CPU package in backend/knowledge_base. Native
CLI/gateway/UI remain unchanged; an independent CLI is sufficient for this phase.

## Selected numerical substrate

Use Python standard-library double precision, math.lgamma/log1p/exp/fsum and
finite sums. No numerical packages are installed in the development interpreter.
Avoid a general-purpose special-function implementation: the exact reference
restricts Beta shapes to positive integers. Its CDF is a finite binomial sum,
its digamma differences are finite harmonic sums, and its quantiles use bounded
bisection. Noninteger priors/power-Beta updates are explicitly unsupported.
The richer model is a finite discrete posterior, so normalization, KL and mutual
information require only exact finite-outcome sums (up to floating error).

## Models, alternatives and operational defaults

| Engine | Reference | Candidate | Decision |
|---|---|---|---|
| Impression | Beta(2,2) plus independent Bernoulli updates | Discrete probability grid with anchored logistic difficulty and explicit fair-bit contamination | Beta is the clean exchangeable default; grid is experimental/context-aware |
| Capability | Raw fraction + Wilson interval and minimum five independent tasks | Beta posterior / grid posterior on reference-task success probability | Report all methods, not an IQ score |
| Assessment | Seeded random and largest latent uncertainty | Exact binary-outcome expected information per declared cost | Proposals only, approved development pool, no execution |
| Adaptation | Cumulative posterior | Optional geometric discount toward base prior | Cumulative default; discounted variant explicitly approximate and separately evaluated |

Fractional power-Beta weighting was considered but rejected as a model of
observation noise: it is generalized Bayes, not the exact posterior for an
arbitrary confidence score. A finite noisy-response likelihood is explicit.
Knowledge tracing with learning/forgetting transitions was considered but not
selected: a fixed student does not acquire skill merely because we observe it,
and slip/guess/transition parameters are underidentified in sparse evidence.
Multiskill latent attribution and complex amplitudes are deferred.

## Domains, initialization and exact update order

Binary outcomes y belong to {0,1}; durations/memory have their own semantics and
are never converted to binary successes or zeros. A scope fixes model/checkpoint,
agent configuration, protocol, reference task distribution, difficulty anchor,
mode, metric and relevant environment. Distinct scopes never silently merge.

Reference: q~Beta(a,b), a=b=2 by default, integer positive priors bounded to
100 each. Before an eligible independent observation, p=a/(a+b). After it,
a'=a+y and b'=b+1-y. State size O(1), sufficient-statistic update O(1).
CDF I_t(a,b)=sum[j=a..a+b-1] BinomialPMF(j; a+b-1,t), evaluated in log space
using the smaller tail and complement. Quantiles use 60 bisection steps.
psi(m)-psi(n)=H_(m-1)-H_(n-1); no Euler constant is needed in KL differences.

Candidate: G=201 midpoint q-grid points q_g=(g+.5)/G, g=0..G-1. Initial masses
are proportional to q_g^(a-1)(1-q_g)^(b-1). This is a discrete prior approximating
the continuous Beta density, not an exact continuous posterior. theta_g=logit(q_g)
is a reference logit; uniform q spacing means nonuniform theta spacing.

For independently anchored task difficulty d and known signal probability r:
p_g=r*sigmoid(theta_g-d)+(1-r)/2, r in [0,1]. Noise means an independent fair bit,
not an inferred probability that a checker is truthful. Unverified evidence is
excluded regardless of r. Without a numeric difficulty, use an explicitly
exchangeable reference-task model; numeric difficulty without an anchor abstains.
Likelihoods use stable log-sigmoid and log-sum-exp mixtures. Update log mass by
log pi'_g = log pi_g + log Bernoulli(y;p_g), then normalize. State/update O(G).
r=0 gives an outcome-independent likelihood and exactly no posterior revision.

The optional discount policy pools log masses as rho*log pi+(1-rho)*log pi_base,
rho=.98 per eligible, informative, independent event before updating. It is an
engineering generalized filter, not stationary exact Bayes. It is not triggered
by surprise and does not act on rejected/duplicate/noise-only evidence.

## Scores and information

Only a forecast committed before both ledger ingestion and observed_at may be
called prequential. Forecasts fix task/attempt/context and retain their prior
reference. Missing, late or incompatible forecasts have null scores plus reason;
there is no retrospective invention of an expectation.

Residual=y-p; Brier=(y-p)^2; surprise/log loss=-log P(y), in nats. An externally
declared impossible outcome yields a model-mismatch diagnostic and null finite
score, not a silently clipped infinity. Posterior KL is separate from surprise.
Beta KL uses log beta and integer digamma differences; grid KL is sum p' log(p'/p).
Errors below -1e-10 are numerical failures; tiny roundoff may be set to zero with
the tolerance recorded. No entropy, score or evidence weight is called intelligence.

For each finite assessment, enumerate y=0,1 and compute
IG=sum_y P(y)*KL(pi(.|y)||pi). Hypothetical posteriors are independent immutable
values. Cost-aware ranking uses nats per declared cost unit, never a dimensionless
mixture with difficulty/style/surprise. Unknown/zero cost, protected split,
unapproved/repeated group, incompatible scope and budget violations are excluded.
Tie-breaking is stable candidate ID. Zero budget yields no action.

## Capability interpretation and targets

Reference-task probability is q_g at difficulty zero; anchors identify that scale.
If other reference tasks are introduced they require a new distribution/version.
Targets tau are explicitly configured in [0,1], never learned from the same
responses. Report E[q], a 95% equal-tail credible interval, max(0,tau-E[q]),
E[max(0,tau-q)] and P(q<tau), plus prior sensitivity and independent counts.
Beta expected shortfall is tau*I_tau(a,b)-a/(a+b)*I_tau(a+1,b).
Grid quantities are finite weighted sums. Wilson uses z=NormalDist.inv_cdf(.975).

Minimum independent evidence is five. A posterior decision uses probability .95;
wide intervals (width>.6) remain insufficient. These are provisional operating
defaults, not guarantees of mastery or causal diagnosis. A target change changes
interpretation only. No target/no evidence gives unassessed, not zero ability.
Multiskill outcomes stay auditable but do not update separate skill likelihoods.
No prerequisite/parent propagation occurs.

## Dependence, leakage, transactions and replay

Use first eligible attempt per connected dependence component, linking explicit
group, task, content hash and parent lineage within scope. Raw attempt counts and
effective evidence mass are separate. A newly discovered dependence bridge or
correction triggers deterministic rebuilding, not a second contribution.
Protected/invalid ancestry taints derived records. Adaptation is development or
synthetic only; training export additionally needs explicit permission and license.
Protected outcomes live in the audit/reporting route and never inform proposals.

SQLite ingestion order is authoritative. An append-only stream contains configs,
committed forecasts and raw evidence; corrections append superseding records.
Original forecasts remain immutable when corrected evidence is replayed. Active
evidence is reduced in ingestion order, with superseded records excluded. This
can revise state but never fabricates an earlier forecast. Transactional derived
snapshots/revisions are recoverable from the stream. Numerical policy code is
independent of SQLite and of other engines' private state.

## Validation and experiments planned before final evaluation

Analytical cases A–I: conjugacy/KL, duplication/noise, missing versus weak skills,
anchored difficulty/wrong anchors, diagnostic ambiguity, noisy-TV mutual
information, runtime comparability/censoring, shared evidence and rollback, and
protected/tainted export. Grid refinement 101/201/401/801 points is compared with
closed-form reference quantities, plus independently integrated KL.

Freeze a manifest before final comparisons: ten held-out seeds, seven scenarios,
matched candidate pools/cost budgets, declared priors/noise/difficulty and metrics.
Use calibration/Brier/log loss, common-scale error/coverage, decisions/abstention,
information/cost and measured CPU time/storage. Compare uniform and heterogeneous
difficulty separately, add matched-information grid/noise ablations, retain all
seeds and failures. No superiority or neural-model improvement is promised.
