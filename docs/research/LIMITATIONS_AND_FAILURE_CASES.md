# Limitations and failure cases

## Statistical scope

The implemented estimand is a student's binary success probability on a declared
reference task distribution, conditional on model/checkpoint, agent and evaluation
protocol. These estimates are neither general intelligence nor causal knowledge
diagnoses. The student is not trained when its statistical profile changes.

The Beta reference assumes independent, exchangeable, perfectly observed binary
outcomes. It refuses difficulty-shifted or noisy evidence rather than silently
applying its likelihood. The grid candidate assumes externally established
difficulty anchors and an independent fair-bit contamination probability. These
parameters are inputs, not inferred verifier confidence. Wrong anchors are an
observed failure: in the frozen wrong-difficulty experiment, grid_noise mean Brier
was .2417 versus .2145 for naive Beta. See [all results](EXPERIMENT_RESULTS.md).
Unknown reliability, selection bias, adversarial contamination and missing-not-at-
random outcomes are not solved by the contamination channel.

The finite grid omits exact endpoints and approximates a continuous Beta prior.
Intervals/target probabilities depend on resolution and prior; grid-convergence
tests cover selected cases, not every concentrated or boundary distribution.
The exact reference supports positive integer Beta shapes only; noninteger/power
priors are refused. Equal-tail intervals are Bayesian credible intervals. Wilson
intervals describe an observed-response proportion, which differs from normalized
reference skill under difficulty/noise.

Minimum five independent observations, .95 decision probability, width .6 and
Beta(2,2) are provisional operating defaults, not calibrated education standards.
An unassessed/insufficient profile is not a demonstrated weakness. A multiskill
failure remains ambiguous; it updates none of the individual skills. Taxonomy
prerequisites do not propagate inferred deficiencies. Diagnoses retain plausible
outcome explanations without attributing causes to neural parameters.

## Evidence and operational limits

Explicit task/group IDs, content hashes and ancestry cap dependent evidence.
Unmarked semantic near-duplicates cannot be discovered automatically. Protected
splits and invalid ancestors taint their descendants and hash aliases; correctness
depends on truthful source metadata. Export requires explicit license/permission
and eligible ancestry. It contains metadata, not source code or training data.

Duration and memory comparisons require compatible contexts; censored/timeout
observations remain diagnostic. No continuous posterior, censored survival model
or runtime-to-skill likelihood has been implemented. There is no arbitrary
multivariate observation likelihood. No intervention association estimator is
implemented: synthetic intervention records store an observed delta only.

Discounting is an optional generalized filter, not exact stationary Bayes or a
validated change detector. There is no guaranteed drift-detection delay or false
alarm control. Main experiments retain failures, include contaminated/misspecified
conditions and compare common score masks; synthetic results do not establish
performance on real student programs. Ten seeds and bootstrap intervals provide
limited exploratory precision. Wall times include uncontrolled scheduling.

## Engineering and resource limits

Grid numerical updates cost O(G); assessment evaluation costs O(CG). The direct
engine facade replays its in-memory ledger on new observations and can cost
O(E²G) over a stream. The durable runtime uses incremental sufficient statistics
when independence/exclusion decisions are unchanged; corrections, dependency
bridges or taint can require O(EG) rebuilds. Dependency scans, event loading and
full snapshots still grow with history. A numerical update benchmark is not an
end-to-end storage throughput benchmark. The default event cap is 10,000 and
candidate cap 256; SQLite is limited to 32,768 pages (normally about 128 MiB).

Canonical hashes detect accidental changes, not a malicious database operator.
Raw audit access is privileged by convention, not a multi-tenant authorization
system. The input loader rejects environment files, symlinks and oversized JSON;
this does not make the application a hardened sandbox. Same-runtime replay is
tested exactly; cross-platform floating results should be compared within 1e-10,
and floating snapshot hashes are not promised portable across implementations.

Only Python 3.15.2/macOS arm64 was exercised. Python 3.11+ compatibility is the
intended baseline, not a tested OS/version matrix. Genuine isolated execution is
unavailable in the current CodeJudge setup. Existing native UI/CLI/gateway paths
still expose their prior availability states; they are not connected to this
standalone statistical CLI. NNM, inference, crawler, neural training, deployment
and model improvement are outside this implementation.
