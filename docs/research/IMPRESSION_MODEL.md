# Impression implementation v1

Source: backend/knowledge_base/athena_knowledge/{impression,policies,mathematics}.py.
This is explicit statistical learning about a declared student's observations;
there is no neural parameter update. Runtime commits forecasts; the independently
callable mathematical engine can also revise a declared prior without a forecast,
but then prequential scores remain unavailable.

## State and likelihoods

For each (model, checkpoint, agent, protocol, reference distribution, hardware
regime, metric, skill, policy), keep independent sufficient statistics. The
operational reference is Beta(a,b), initially Beta(2,2), a,b positive integers.
For an eligible independent y in {0,1}: a'=a+y, b'=b+1-y. Predict p=a/(a+b).
This is exact conjugacy under the independent Bernoulli/reference-task assumption.
The reference refuses conditioned nonzero-difficulty or contaminated channels
rather than calling an arbitrary weighted Beta posterior exact.

The experimental finite grid has midpoint q_g=(g+.5)/G, G=201 by default and
21<=G<=2001. Prior mass is proportional to q_g^(a-1)(1-q_g)^(b-1). Its latent
coordinate is theta_g=log(q_g/(1-q_g)). With independently anchored difficulty d,
the signal probability is sigmoid(theta_g-d). Observed probability is
r*sigmoid(theta_g-d)+(1-r)/2. r is a supplied signal-channel probability, not an
unverified confidence score learned from the outcome. r=0 supplies no information.

Log posterior mass is log prior mass + log likelihood - logsumexp. Softplus,
log1p and log-domain mixture summation handle extreme probabilities without
concealing impossible observations through arbitrary epsilon clipping. This is
exact Bayes on the finite support and an approximation to a continuous model.
Grid refinement is tested against closed-form Beta quantities. Boundary mass is
reported; the grid cannot represent arbitrarily extreme reference probabilities.

grid_difficulty_v1 ignores contamination as a controlled ablation.
grid_discount_v1 first pools log masses toward the base prior with rho=.98, then
applies informative evidence. This is a generalized forgetting filter, not exact
stationary Bayes. It is opt-in and does not learn a neural model. Noise-only,
rejected or duplicate evidence does not trigger forgetting.

## Forecasts versus revisions

Runtime.predict fixes scope, task/attempt, prior ID, policy, clock provenance and
Bernoulli distribution before committing an expectation. A forecast must precede
both evidence ingestion and the declared observed_at timestamp. Its clock may
not precede already-known evidence. An immutable issued forecast is retained
through correction/replay; missing/late/incompatible forecasts are not fabricated.

For valid prequential forecasts: residual=y-p, Brier=(y-p)^2 and log loss/surprise
is -log P(y) in nats. Signed error is distinct from surprise. Impossible declared
events produce a model-mismatch reason and null finite log score. A completed
audit record can have no valid forecast and still update an eligible prior.

Realized revision is KL(posterior || prior), independent of Brier or surprise.
For Beta it is

```text
log B(a,b)-log B(a',b')
+ (a'-a)[psi(a')-psi(a'+b')]
+ (b'-b)[psi(b')-psi(a'+b')].
```

Integer digamma differences use finite harmonic sums; log beta uses math.lgamma.
The implementation is checked against ln(2)-7/12 for Beta(3,2)||Beta(2,2) and an
independent Simpson integral. Grid KL uses the normalized log masses directly.
For the discounted filter, KL describes total policy-state revision including
forgetting; it must not be interpreted as purely observation-induced Bayesian
information. Negative results below -1e-10 are numerical failures; only tiny
roundoff is clipped to zero.

## Reliability, dependence and exceptional evidence

Normalization gates split, verification, mapping, missing metrics, infrastructure
faults and multiskill ambiguity. First eligible contribution per transitive
task/group/content/lineage component limits dependence. Duplicate IDs are
idempotent; conflicting IDs fail. Corrections append records and rebuild active
state. Direct engine calls provide a small storage-free replay facade; production
local persistence uses the transactional runtime.

Continuous runtime/memory records remain auditable but have no Bernoulli or
continuous posterior. Comparable positive-runtime residuals/log ratios are
implemented separately; timeouts are censored, never zero runtime. Positive
continuous distributions and intervention-association models are deferred.
Synthetic intervention records can be stored with a delta and matched-control
metadata; no intervention executes and no causal effect is inferred.

Core update cost is O(1) for Beta and O(G) for the grid. Integer-CDF queries are
O(a+b); quantiles use 60 bounded bisection steps. SQL snapshots also include
compact per-scope state and dependence metadata; corrections/dependence changes
cost O(E*G) replay. The direct convenience facade replays its small in-memory
history, so cumulative direct-call workloads can cost O(E^2*G).
