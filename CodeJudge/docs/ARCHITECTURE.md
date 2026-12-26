# Architecture and contracts

Dependency direction: editors/CLI → orchestrator → immutable contracts,
language adapters and analyzers. Judge/benchmark → isolation interface.
Reporting consumes contracts plus the Python standard library. There are no
ATHENA imports, model calls, network dependencies or global mutable analyzer state.

`SourceUnit` snapshots a bounded file once, records its original-byte SHA-256 and
encoding, and retains text in memory. `analyze` verifies the snapshot hash before
work. Files over 256 KiB, environment files and unsupported languages are refused.
Python encoding cookies are respected. No target module is imported. Source ASTs
are limited to 30,000 nodes; recursive analyzer exhaustion returns inconclusive.
The in-process Python parser is for local use, not a hostile multi-tenant service.

`Policy` and `AnalysisRequest` are frozen. Dimensions and enabled analyzers are
validated. Policies identify fixed rules/budgets and are recorded per report;
there is no mutable policy database. Immutable result objects include findings,
normalized structures, explanation trees, complexity claims, run/test results
and metrics. Public fixtures and policies are operator inputs, never candidate
writeable files or training data produced from protected outcomes.

Python has separate AST parsing, structure extraction, quality/numerical rules,
symbolic composition, restricted recurrence handling and exact algorithm
patterns. The C++ adapter consumes Clang JSON AST and compiler diagnostics.
Its cost engine supports scalar counted loops and propagates unsupported calls,
overloaded/dependent operators, allocations and control flow as unknown.
Compilation database `command` strings are never evaluated. Argument arrays
allow only the executable/source/-c and one approved language-standard flag.

Reports are merged in deterministic source/rule order. Schemas use semantic
version 1.0.0 in `schemas/` and are bundled in the wheel. The dependency-free
validator implements the subset used by the report schema (`type`, `$ref`,
`anyOf`, object fields, arrays, enums, patterns and numeric/string bounds).
ProblemSpec validation additionally checks unique fixture IDs, finite tolerance
values, aggregate fixture bytes, dimensions and resource budgets. UTF-8 JSON
fixture strings become exact bytes without whitespace normalization at ingestion.

Shareable reports contain hashes, locations and structured evidence, not full
source or hidden inputs/expected outputs. Compiler diagnostics retain stable
categories and positions, while raw messages are omitted to avoid leaking paths.
This trades compiler message detail for a smaller shareable evidence surface.

Cancellation: library callers may supply a threading.Event. Requests check it
before/after Python analysis; Clang tooling polls it while running. Tooling has a
10-second deadline and 8 MiB combined output cap, with process-group cleanup on
POSIX. Python analysis does not promise immediate mid-AST preemption. CLI Ctrl-C
returns exit 4. Editors debounce static analysis and reject stale generations.

Errors: invalid inputs exit 2; file/tool I/O errors exit 3; syntax/Clang parse
errors exit 1. Missing capabilities, cancellation and unevaluable gates exit 4.
For dynamic reports infrastructure errors take precedence over inconclusive,
which takes precedence over evaluated failures; mandatory complexity uncertainty
cannot turn a concrete wrong-answer result into a pass. Static findings are
advisory except actual syntax/compiler errors. No universal score is emitted.

Extension points: a trusted established-runner adapter, additional versioned
library cost contracts, richer C++ dataflow, optional external analyzers and
additional AST patterns. Never treat a runner's self-declared capabilities from
candidate input as authority; in-process adapters are operator-controlled code.
