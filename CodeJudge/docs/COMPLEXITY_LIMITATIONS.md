# Complexity inference and limits

Every implemented static claim is `inferred_under_assumptions` or `unknown`.
There is no formal proof producer. No average-case result is inferred without
an input distribution. Expected hash behavior is explicitly separated from
worst-case bounds. All known bounds are conditional upper bounds, not tightness
or optimality claims. Empirical fits have status empirical and cannot prove a bound.

The symbolic algebra represents constants, variables, sums, products, logarithms,
integer powers, exponential recurrence bounds and unknown. Unknown propagates
through composition. Sequential costs add; branches add their possible costs as
a conservative bound dominating the maximum, rather than pretending a branch
probability is known. Repeated identical terms/constants simplify; full symbolic
dominance simplification (e.g. n+n² → n²) is not implemented.

| Fixture/subset | Result under documented assumptions |
|---|---|
| Scalar linear scan, fixed and dependent constant inner loops | O(n), O(1) auxiliary storage |
| Independent/triangular nested ranges | O(n²) upper bound; early exit does not establish tightness |
| Two declared independent dimensions | O(n*m) |
| Positive-counter doubling / nonnegative-counter halving | O(log n) when the exact unconditional progress pattern is established |
| Typed builtin list sort, repeated n times on n items | O(n² log n); unit-cost comparisons |
| Repeated copies released/rebound each iteration | Peak O(n), not cumulative O(n²), storage |
| Linear decreasing self recurrence | O(n) with constant local cost; stack O(n) |
| Two halving recurrences plus established O(n) local work | O(n log n), with separately accounted stack/storage |
| Recursive Fibonacci restricted recurrence | O(2^n) upper bound, stack O(n); fixed-size arithmetic model |
| Unbounded stdlib functools.cache Fibonacci | Expected O(n), O(n) cache/stack; exact cache decorator import and unit-size cached values |
| Exact half-open typed-list binary-search pattern | O(log n), O(1); sorted/random-access assumptions |
| Exact conventional merge-sort AST pattern | O(n log n), O(n) peak auxiliary storage |
| Exact mark-before-push adjacency-list traversal AST pattern | O(V+E), O(V); valid indices and unchanged adjacency lists |
| Pairwise duplicate detection / set construction | O(n²) / expected O(n); hash-distribution assumption and O(n) set storage |
| Restricted C++ scalar for loops | Constant, independent, triangular and dependent-constant upper bounds |
| Dynamic loops/calls, arbitrary Python dispatch, unsupported recursion or C++ overloads/templates | Unknown |

Algorithm patterns compare full AST structure modulo lexical renaming, not
function names, source regexes or labels. Small structural changes can become
unknown. This is intentional: general alias/dataflow analysis is not implemented.
The exact reference patterns are in analysis/patterns.py; their invariants appear
in each matching report. They are narrow supported algorithms, not a general
formal verification engine. No source is rewritten to fit them.

Python scalar unit cost excludes arbitrary-precision growth, interpreter/GC and
I/O. Typed containers are assumed exact builtin types with fixed-size elements,
not arbitrary subclasses. Module monkey patching and concurrent mutation are
excluded by explicit contracts. Only top-level functions are costed; module
initialization, nested closures and class methods are not fully modeled.

Aliases are tracked for simple typed-container assignments; mutations, indexed
retained storage and unsupported calls generally make a claim unknown. C++
scalar contracts require no overflow/undefined behavior. Standard-header and
template coverage is deliberately limited in trusted host parsing mode.

Benchmark fitting utilities support constant/log/linear/nlogn/quadratic/cubic
families using nonnegative least-squares scale plus intercept and normalized RMS
residuals. They require at least four sizes spanning 8x, retain uncensored outliers,
report ambiguity/overhead/noise and leave censored samples visible in summaries.
They handle one size dimension; multidimensional experiments require independent
sweeps and confounding disclosure by an operator. No real samples were collected
here because no runner is implemented. Synthetic fitter tests are explicitly
test fixtures and are not benchmark results.

Mandatory complexity targets currently return inconclusive unless another
concrete execution failure already determines failure. Inferred or empirical
upper bounds never trigger a hard incompatibility verdict.
