# Execution policy v1

Default: static analysis only. There is no configured isolated-runner adapter,
no container image download, no untrusted-source compilation, no candidate host
execution and no benchmark collection. `test` and `benchmark`, even with
`--authorize-execution`, report ISOLATION_UNAVAILABLE and exit 4 on this machine.
Without authorization they report EXECUTION_NOT_AUTHORIZED. No shell fallback exists.

Trusted-source C++ static parsing is a separate explicit operation. It runs the
local Clang tool with -fsyntax-only and a JSON AST dump; it does not produce or
run a candidate executable. --trusted-source means the operator has reviewed
the source, including any preprocessing directives. It is not a way to sandbox
untrusted code. -nostdinc/-nostdinc++ disable search paths, not absolute include
directives. Do not opt in for adversarial input. Arbitrary flags, compiler
plugins, response files, modules and build scripts are refused.

Before adding an execution adapter, select an established isolation system and
verify platform-specific enforcement. The operator-controlled adapter must
enforce all of: network disabled, no host credentials, minimal read-only inputs,
disposable storage, CPU/memory/process/output limits, isolated compilation and
cleanup. The evaluator, expected outputs, checker and policy remain outside
candidate write access. The runner receives one input, never its expected output.
Capability objects in the library are a trusted adapter contract, not evidence
that an arbitrary binary is safe. No candidate-supplied runner configuration is accepted.

prepare/run/cleanup must honor deadlines and cancellation; prepare must clean up
its own partially-created resources on failure. Every run has a separate result:
accepted, compile_failure, wrong_answer, runtime_error, timeout, memory_limit,
output_limit, infrastructure_error or inconclusive. Truncated output cannot be
accepted. Infrastructure failures are not model failures. Custom checkers are
explicitly unavailable; future checkers must be operator-supplied trusted code,
never a path imported from ProblemSpec.

Supported checkers: exact bytes, whitespace tokens and numeric tokens with
explicit finite nonnegative absolute/relative tolerance. NaN/Inf are rejected
by default. When enabled, NaN only matches NaN and infinities must match sign.
Fixtures use UTF-8 strings encoded to bytes; binary/base64 fixture ingestion is
not implemented. Budgets and schema are checked before tooling/execution.

Strict competitive operation means explicitly authored boundary/random/adversarial
fixtures and configured resource limits. There is no arbitrary style penalty or
short-code reward. Seeded generators and a bounded trusted-predicate minimizer
are available; no protected fixtures are generated from training data or exported
in reports. Passing finite tests never establishes universal correctness.

Benchmarking requires the same established boundary and an explicit measurement
adapter. No implementation ships here. A future adapter must preserve raw
observations/censored samples, enforce aggregate budgets, separate compilation
from execution, capture real toolchain/OS/hardware/seed/flags, use identical inputs
for comparisons and label process-tree RSS limitations. Missing counters remain
null with reason codes. Advisory regression thresholds remain separate from
correctness. No training, reward function or checkpoint promotion is implemented.
