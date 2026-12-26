# Bounded alternatives and consulted material

This is an engineering literature pass, not a novelty survey. No implementation
code was retrieved from another research project. The mechanism names belong to
ATHENA; their mathematical ingredients are established methods.

| Candidate | Equation/state/cost | Strength and limitation | v1 decision |
|---|---|---|---|
| Exact Beta–Bernoulli | a+=y, b+=1-y; two positive shapes; O(1) update | Sparse-data uncertainty and interpretable prior; homogeneous independent binary assumptions | Operational reference, integer shapes only |
| Power-likelihood Beta | a+=w*y, b+=w*(1-y) | Fractional mass can encode a declared generalized update, but confidence weights are not a generative noise model | Considered, not implemented |
| Explicit contamination likelihood | r*p(q,d)+(1-r)/2 on a finite grid; O(G) | Models independently characterized fair-bit noise; loses continuous conjugacy and depends on reliable r | Experimental candidate |
| Cumulative versus discount filter | log pi <- rho*log pi+(1-rho)*log pi_base | Cumulative inference retains history; discount adapts but forgets and is approximate | Both implemented, .98 opt-in discount |
| Raw fraction/Wilson | s/n and score interval; O(1) counts | Transparent, cheap; sparse/heterogeneous/dependent samples need caution | Capability baseline |
| Rasch-style response | sigmoid(theta-d) | Interpretable common-scale response; theta,d have a common-shift ambiguity without anchors | Fixed independent anchors only |
| Knowledge tracing | Binary latent mastery plus guess/slip/transition probabilities | Appropriate for acquisition processes with enough calibration; observation alone need not change student skill | Background considered, not implemented |
| Finite expected information | sum_y p_y KL(post_y||prior); O(A*G) | Distinguishes uncertain parameters from output noise; model-sensitive, greedy per-cost design | Implemented |
| Decision uncertainty objective | H(1[q<tau])-E H(1[q<tau]|Y) | Direct relevance to a target decision, possibly less whole-state information | Considered, deferred |
| Change-point/separate regimes | Sequential regime probability or likelihood ratio | Can preserve old regimes, but requires hazard/threshold calibration and false-alarm evaluation | Deferred; no alarm claims |

## Primary material actually consulted

- [NIST DLMF §8.17](https://dlmf.nist.gov/8.17): definitions and finite-sum identities
  for incomplete beta functions. Used to justify integer-shape CDF evaluation.
- [NIST DLMF §5.5](https://dlmf.nist.gov/5.5): the psi recurrence. Used for finite
  integer digamma differences in the independently checked Beta KL derivation.
- [Gneiting & Raftery (2007), *Strictly Proper Scoring Rules, Prediction, and Estimation*](https://sites.stat.washington.edu/raftery/Research/PDF/Gneiting2007jasa.pdf):
  consulted the paper's scoring-rule discussion and logarithmic/quadratic score
  descriptions. Used to separate forecast quality from belief revision.
- [NIST Technical Note 2119](https://nvlpubs.nist.gov/nistpubs/TechnicalNotes/NIST.TN.2119.pdf):
  consulted the Wilson-interval derivation/examples. The implementation is also
  checked against a hand-computable zero-success example.
- [Lindley (1956), *On a Measure of the Information Provided by an Experiment*](https://doi.org/10.1214/aoms/1177728069):
  bibliographic/publisher page consulted; full text was not accessible through
  the tool. Listed as foundational background; the finite mutual-information
  computation here is independently derived and checked analytically.

Additional background considered but not a claim of full-text review:
Corbett & Anderson, *Knowledge tracing: Modeling the acquisition of procedural
knowledge*, User Modeling and User-Adapted Interaction 4, 253–278,
[DOI 10.1007/BF01099821](https://doi.org/10.1007/BF01099821) (catalogue years vary
between the issue/publication dates 1994/1995). Rasch's *Probabilistic Models for
Some Intelligence and Attainment Tests* (1960) is the historical model family;
the supplied directive already specified the selected logistic response equation.
No claim about originality rests on either unreviewed full text.

Robust estimation/change-point alternatives were considered structurally but
not implemented as a collection of unvalidated algorithms. Complex/quantum
representations were not added: no testable benefit was established for this
binary assessment task. This bounded review does not establish novelty.
