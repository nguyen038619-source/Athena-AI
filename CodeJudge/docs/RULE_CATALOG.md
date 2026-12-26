# Rule catalog v1

All optimization/lifetime warnings are potential issues. Findings include exact
source locations, evidence, limitations and an investigation suggestion. They
never supply an unverified replacement implementation.

| Stable rule | Applicability and evidence | Counterexamples and limits |
|---|---|---|
| PY.SYNTAX | Active interpreter AST parse error | Newer language syntax may require a newer interpreter |
| PY.REPEATED_MEMBERSHIP | `in`/`not in` inside a loop | Sets/mappings, custom dispatch, small collections |
| PY.REPEATED_SORT | sort-named call inside a loop | Shadowed names, changing data, required ordering, adaptive sorts |
| PY.REPEATED_COPY | copy-named method inside a loop | Custom method or required mutable-state separation |
| PY.REPEATED_ALLOCATION | list/dict/set/bytearray call inside a loop | Shadowed names; fresh storage can be necessary |
| PY.REPEATED_SLICE | AST slice inside a loop | Views/custom indexing may avoid copying |
| PY.LOOP_INVARIANT_CANDIDATE | len(name) without a direct loop assignment to that name | Aliases mutate objects, __len__ has effects, builtin len is already constant |
| PY.STRING_CONCAT_LOOP | += inside a loop on a string-initialized/annotated binding | CPython local-string optimization, later rebinding, aliases |
| PY.UNUSED_BINDING | No syntactic load of a local assignment in the same function | Reflection, locals(), closures; no liveness proof |
| PY.UNREACHABLE_STATEMENT | Follows unconditional local control transfer | Local syntactic observation, not full-program reachability |
| PY.EXCESSIVE_NESTING | Loop depth exceeds policy threshold | Nesting alone says nothing about asymptotic cost |
| PY.LITERAL_ZERO_DIVISOR | Literal numeric zero denominator | Unreachable code or overloaded arithmetic; advisory |
| PY.RESOURCE_LIFETIME | open() outside direct with management | Explicit close, ownership transfer or a shadowed function |
| CPP.COMPILER_ERROR | Restricted Clang parse diagnostic | Dependent on compiler/version and intentionally missing headers |
| CPP.COMPILER_WARNING | Clang -Wall/-Wextra/-Wshadow/-Wconversion/-Wunreachable-code diagnostic | Not a proof of a defect; diagnostic details are intentionally omitted |
| CPP.ZERO_DIVISOR | Clang zero-divisor diagnostic | May occur only on an unreachable path |
| CPP.NARROWING | Clang conversion/precision diagnostic | Intentional conversions may be valid |
| CPP.POTENTIAL_OVERFLOW | Clang overflow diagnostic | No general range analysis or overflow proof |
| CPP.REPEATED_SORT | AST call referencing sort/stable_sort inside a loop | Custom named functions and necessary ordering |
| CPP.REPEATED_SEARCH | AST call referencing find/find_if/search inside a loop | Hash lookup, custom semantics, short ranges |
| CPP.REPEATED_COPY | AST construction with a const-reference constructor inside a loop | Necessary copies, custom types and copy elision |
| CPP.REPEATED_ALLOCATION | CXXNewExpr inside a loop | Necessary fresh allocation or ownership transfer |
| CPP.RESOURCE_LIFETIME | Raw CXXNewExpr outside a loop | RAII, ownership transfer or later delete; no leak proof |
| CPP.EXCESSIVE_NESTING | Loop AST depth exceeds threshold | Advisory only |

Python integer narrowing/overflow is not emitted for arbitrary-precision builtin
integers. C++ string concatenation and general loop-invariant dataflow are not
implemented. Optional Ruff/clang-tidy adapters are unavailable and report their
availability in doctor; their results are never substituted for original rules.

Python warnings use structural descriptions rather than literal-bearing source
snippets. Clang findings use compiler/AST provenance. Syntactic warnings may be
false positives, including in unreachable statements; only syntax/compiler
errors affect the static failure exit code.
