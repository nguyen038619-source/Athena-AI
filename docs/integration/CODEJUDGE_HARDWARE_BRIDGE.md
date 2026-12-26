# CodeJudge and hardware evidence bridge

`backend/knowledge_base/athena_knowledge/integration.py` supplies two local adapters.
This is an additive boundary: existing CodeJudge, native hardware code, UI, CLI
and gateway are unchanged. To import both existing Python adapters, add
`CodeJudge/src` and `hardware_palace/python` alongside `backend/knowledge_base` to
`PYTHONPATH`. No child program is executed by this bridge.

`from_codejudge(report, scope, task, attempt_id, ...)` validates the actual
CodeJudge report schema and requires an empirical scope for real reports. Only
coherent, conclusive test verdicts yield a verified binary correctness observation.
All tests accepted means one success; a verified student failure means one failure.
Compiler/runtime/timeout categories remain explicit. Ten checks on one submission
do not count as ten independent successes. Unavailable sandbox, absent tests,
static-only results or inconsistent summaries yield unknown/nonadaptive evidence.

The integration suite actually invokes current CodeJudge static analysis through
a subprocess and validates its report. It does not invent executed tests or a
model success. A separate schema-compatible ten-test report is explicitly labeled
synthetic using `fixture=True`; it verifies aggregation only. No genuine isolated
program execution or student model inference is claimed.

Symbolic complexity assessments remain symbolic source observations. They are
retained with provenance, not converted into measured runtime or skill deficiency.
Task mappings require an approved, versioned source; ambiguous multiskill reports
remain diagnostic. No source code from a GitHub repository is downloaded here.

`hardware_reference(snapshot)` validates the actual hardware-palace Python-shim
snapshot and preserves environment identity. The integration test invokes the
native scan. This measures the collector machine; it does not prove CodeJudge
executed inside that environment. Runtime/memory comparability also requires a
matching judge environment, compiler, build flags, workload and protocol. Missing
or mismatched contexts abstain; timeouts are censored, not numeric zeros.

The runtime ingests the normalized evidence once, then passes it independently
to Impression and Skill Gap. An Impression KL/surprise value is never fed back as
a new correctness outcome. Training permission and licensing default to unknown;
explicit permission and clean ancestry are required even for metadata exports.
Future caller wiring belongs at this boundary, not inside either numerical engine.
