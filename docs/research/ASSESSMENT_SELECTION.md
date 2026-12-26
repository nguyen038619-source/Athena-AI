# Finite assessment selection v1

The default candidate uses a finite posterior pi_g and an independently declared
binary likelihood L_g(a)=P(Y=1|q_g,a). Exact outcome enumeration gives

```text
p_y = sum_g pi_g * P(y|q_g,a)
pi_g|y = pi_g*P(y|q_g,a)/p_y
IG(a) = sum_y p_y * KL(pi(.|y) || pi).
```

Zero-probability outcomes contribute zero. Sums use normalized masses and safe
zero-mass handling. Hypothetical posteriors are temporary tuples; scoring does
not mutate actual distributions. No Monte Carlo is needed for two outcomes.

The candidate ranks IG/cost (nats per explicitly declared cost unit), choosing
the smallest task ID on a tie. This is greedy information per cost, not a proof
of optimal multi-step experimental design. Zero/unknown cost is excluded rather
than divided by zero. Different cost units cannot be mixed. Cost estimates are
operator inputs, not measured costs unless explicitly provided as such.

The pool is finite (<=256), explicitly registered and approved, development or
synthetic only, with supported single-skill mappings/reference/difficulty anchors.
Already-used tasks/groups, protected/tainted task IDs, insufficient budget and
unknown mappings are rejected. Zero budget/no informative eligible task yields
no_action. Outputs are proposals; the engine never runs tasks or acquires data.
The persistent runtime records the proposal and state/configuration/pool hashes
without changing mathematical state.

Baselines are seeded random eligible choice, largest posterior variance and a
deliberately naive predictive-entropy policy. The latter can seek aleatoric noise.
With two equally probable latent values, an assessment that reports the correct
value with probability .9 has IG=ln(2)-h(.1)=.3680642071684971 nats. An independent
fair bit has IG=0 despite the same predictive entropy ln(2). Independent tests
verify this identity; the ten-seed noisy-TV experiment confirms the intended
behavior in the actual selection interface.

An alternative target-decision entropy objective was considered: reduce the
uncertainty of the event q<tau rather than all of q. It is not implemented in v1.
Discounted/nonstationary lookahead is also not implemented; stationary finite
information calculations describe the current supported response model. No
unconstrained curiosity, hidden-outcome access, quantum dependency or autonomous
training bridge is present.

Scoring cost is O(A*G) time and temporary O(G) per candidate, plus sorting A
scores. Pool G resolution and A are bounded; actual scaling measurements are
recorded in backend/knowledge_base/experiments/scaling-v1.json. Metadata quality,
prior and likelihood misspecification can change rankings; high information under
a wrong model does not guarantee useful knowledge or a better coding model.
