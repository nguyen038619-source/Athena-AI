# Skill Gap implementation v1

Skill Gap is an independent view of the original evidence, not a second
likelihood applied to Impression's posterior. Both views can use the same
mathematical policy, but their posteriors are never multiplied together as if
they represented independent observations. The student's actual competence is
not changed by observing it.

## Taxonomy and scope

The initial taxonomy has graph traversal, sorting and binary search. Stable IDs,
versioned descriptions, parents and optional prerequisites are supported, with
cycle/dangling checks. Prerequisites are curricular hypotheses; no mastery or
failure automatically propagates. Human/dataset/synthetic mappings differ from
inferred mappings. Unspecified JSON mappings default to inferred and unapproved.
Multitag tasks remain neutral for individual likelihoods and remain auditable.

Scopes distinguish student, checkpoint, tools/agent configuration, evaluation
protocol, reference distribution, difficulty anchor, metric and known hardware.
Distinct scopes never pool automatically. This intentionally sacrifices some
sample efficiency rather than silently equating different evaluation conditions.

## Estimates and uncertainty

Report raw attempts, independently admitted group observations, accepted/failed
counts and unavailable evidence separately. The transparent baseline is the
observed group success fraction with a 95% Wilson interval. It estimates the
observed channel/task mix; it is not a difficulty/noise-normalized ability score.

For p_hat=s/n and z=NormalDist.inv_cdf(.975), Wilson center is
(p_hat+z²/(2n))/(1+z²/n), radius is
z*sqrt(p_hat*(1-p_hat)/n+z²/(4n²))/(1+z²/n). n=0 yields unknown, not zero ability.
The interval presumes independent, identically distributed Bernoulli observations;
heterogeneous channels and selective missingness can invalidate that coverage.

Candidate posteriors use the reference Beta or the finite noise/difficulty model
specified in IMPRESSION_MODEL.md. The target is a success probability on the
declared reference task distribution, not a latent logit. Independent difficulty
anchors identify the common reference scale; the response itself cannot estimate
its own difficulty. Without a numeric difficulty, the model is explicitly
exchangeable on the declared reference distribution, not absolute IRT ability.

For configured tau in [0,1], report:

```text
point_gap = max(0, tau-E[q])
expected_shortfall = E[max(0,tau-q)]
gap_probability = P(q<tau).
```

Beta shortfall is tau*I_tau(a,b)-a/(a+b)*I_tau(a+1,b). The grid uses finite sums.
Also report prior quantities, variance, credible interval, boundary mass where
applicable and policy-specific informative observations. An r=0 channel adds
no informative capability count for the noise-aware model. Unsupported reference
contexts cannot become confident mastery merely from a concentrated prior.

## Decision categories

No target or usable evidence: unassessed. Below five informative independent
observations, or interval width above .6: insufficient evidence. Otherwise a
posterior gap probability >=.95 indicates likely_below_target; <=.05 indicates
likely_meeting_target. Intermediate values are inconclusive. No compatible
reference-policy observations gives invalid_comparison. Constants are provisional
and configurable, not universal guarantees or mastery definitions.

The same five successes need not establish a .8 target: priors and interval
uncertainty remain visible. A different target changes interpretation, not the
historical distribution. Posterior decision probabilities are not frequentist
sequential-error guarantees or simultaneous confidence across many skills.

## Diagnosis and data gaps

Explicit outcome categories and preserved symbolic complexity evidence support
qualitative diagnostic hypotheses: compilation compatibility, resource mismatch,
algorithm/implementation/boundary ambiguity, unavailable evaluator or insufficient
evidence. A proven complexity claim and a timeout are distinct inputs. An inferred
complexity claim never becomes a proof or milliseconds. Causes have null
probabilities and no neural-layer attribution. There is no keyword classifier.

Internal knowledge gap concerns missing/uncertain evidence. Downstream gap
concerns the configured student's reference-task probability. Candidate data gap
is explicitly a hypothesis requiring controlled intervention; none is established
just because a task fails. No training, crawler or remediation executes.
