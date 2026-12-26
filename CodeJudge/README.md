# ATHENA CodeJudge

A standalone, local code-analysis package. It imports no ATHENA internals and
does not change the native desktop, gateway, model training or research modules.
Start here with `cd ~/Athena/CodeJudge`.

Python AST analysis, trusted-source Clang diagnostics/AST analysis, conservative
complexity claims, source-linked suggestions, versioned JSON reports, checker
semantics and editor adapters are implemented. **No isolated runner is shipped.**
Dynamic judging and benchmarking return explicit unavailable results and exit 4.
There is no host execution fallback and no timing or benchmark improvement claim.

## Run without installation

Requires Python 3.11+; the Python library has no third-party runtime dependencies.

```sh
cd ~/Athena/CodeJudge
PYTHONPATH=src python3 -m codejudge doctor --format json
PYTHONPATH=src python3 -m codejudge analyze examples/linear.py
PYTHONPATH=src python3 -m codejudge analyze examples/quadratic.py --format json
PYTHONPATH=src python3 -m codejudge analyze examples/unknown.py
```

For operator-reviewed C++ source only, opt in to host Clang parsing:

```sh
PYTHONPATH=src python3 -m codejudge analyze examples/scan.cpp --trusted-source
```

Clang never generates or runs a candidate executable in this mode. Host parsing
is **not a sandbox**. Untrusted C++ parsing/compilation is refused. Standard
include search paths, arbitrary flags, build scripts, modules and plugins are
disabled; this limits which C++ sources can be analyzed. Only a single approved
`-std=c++NN` flag is accepted from an explicitly selected compilation database.

## Local installation

Install into a disposable or user-chosen environment; do not modify system Python.
No network access or dependency download is needed when Python and pip exist.

```sh
python3 -m pip wheel --no-index --no-deps --no-build-isolation --wheel-dir /tmp/codejudge-wheels .
python3 -m pip install --no-index --no-deps --target /tmp/codejudge-install /tmp/codejudge-wheels/athena_codejudge-0.1.0-py3-none-any.whl
PYTHONPATH=/tmp/codejudge-install /tmp/codejudge-install/bin/athena-judge doctor
```

The offline build backend is included in the package. A test script verifies the
wheel, bundled schemas and installed entry point outside the source tree:

```sh
python3 scripts/check.py
```

## Public API

```python
from codejudge import AnalysisRequest, SourceUnit, analyze
from codejudge.reporting import render

report = analyze(AnalysisRequest(SourceUnit.from_path("solution.py")))
print(render(report, "json"))
```

`judge` and `benchmark` are separate APIs in `codejudge.judging` and
`codejudge.benchmarking`. They require explicit execution authorization and a
trusted operator-supplied runner adapter enforcing every isolation guarantee.
The CLI deliberately has no arbitrary runner-command configuration.

## Evidence and limitations

The linear/quadratic examples produce conditional `O(n)` / `O(n^2)` upper bounds.
The pairwise and hash-set duplicate examples show `O(n^2)` and **expected** `O(n)`
under stated builtin and hash-distribution assumptions. Hash storage is `O(n)`;
these are inferred bounds, not measured memory tradeoffs.

Exact restricted patterns cover half-open binary search, a conventional merge
sort and adjacency-list graph traversal. Other implementations can remain
unknown. There is no formal prover, optimality result, average-case inference
without a distribution, universal score or automatic source rewrite.

Reports use zero-based, end-exclusive Unicode codepoint coordinates; CLI text
uses one-based locations. Editor adapters convert to their native column units.
Reports omit source contents, expected outputs and raw compiler messages and
redact recognizable credentials and private paths. Review reports before sharing
because arbitrary identifier names can themselves contain private information.

Exit codes: 0 completed/pass; 1 evaluated failure; 2 invalid request;
3 infrastructure error; 4 unsupported/inconclusive requested gate. A completed
static analysis can contain unknown complexity claims; it is not an execution
verdict. JSON errors are versioned error envelopes, not evaluation reports.

See [handover](docs/HANDOVER.md), [architecture](docs/ARCHITECTURE.md),
[rules](docs/RULE_CATALOG.md), [complexity limits](docs/COMPLEXITY_LIMITATIONS.md),
[execution policy](docs/EXECUTION_POLICY.md) and [editor setup](docs/EDITOR_SETUP.md).
Licensing is pending owner approval; see [license proposal](LICENSE-PROPOSAL.md).

Optional hardware context is available through `--hardware-snapshot FILE` when
the independent hardware_palace Python shim is on PYTHONPATH. Separately collected
telemetry/characterization can be attached without changing correctness or Big-O.
See [the hardware bridge](../hardware_palace/docs/CODEJUDGE_HARDWARE_BRIDGE.md).
