"""Deterministic composition and request validation; no execution of candidates."""
from dataclasses import replace
import hashlib
import platform
import sys
from .contracts import EvaluationReport, MAX_SOURCE_BYTES, SCHEMA_VERSION
from .languages import cpp, python
from .analysis import complexity, quality


def analyze(request, *, cancel=None):
    source, policy = request.source, request.policy
    if source.language not in {"python", "cpp"}:
        raise ValueError("UNSUPPORTED_LANGUAGE")
    try:
        encoded = source.text.encode(source.encoding)
    except (LookupError, UnicodeError) as error:
        raise ValueError("SOURCE_ENCODING_ERROR") from error
    if len(encoded) > MAX_SOURCE_BYTES:
        raise ValueError("SOURCE_TOO_LARGE")
    if hashlib.sha256(encoded).hexdigest() != source.hash:
        raise ValueError("SOURCE_HASH_MISMATCH")
    if not request.dimensions or len(request.dimensions) > 8 or len(set(request.dimensions)) != len(request.dimensions) or any(not d.isidentifier() for d in request.dimensions):
        raise ValueError("INVALID_DIMENSIONS")
    if set(request.enabled_analyzers) - {"structure", "complexity", "quality", "numerical"}:
        raise ValueError("UNKNOWN_ANALYZER")
    if type(policy.max_ast_nodes) is not int or not 1 <= policy.max_ast_nodes <= 30000 or type(policy.max_nesting) is not int or not 1 <= policy.max_nesting <= 20 or type(policy.trusted_cpp) is not bool or not isinstance(policy.id, str) or not policy.id or len(policy.id) > 64:
        raise ValueError("INVALID_POLICY")
    report = EvaluationReport(SCHEMA_VERSION, source.hash, source.language,
        (("codejudge", "0.1.0"), ("python", platform.python_version())), policy.id, "completed",
        environment=(("os", platform.system()), ("architecture", platform.machine())),
        limitations=("Static findings and inferred upper bounds do not prove correctness, tight complexity or optimality.",
            "Ruff and clang-tidy are not integrated; no output from external analyzers is substituted.",
            "Source snapshots are bounded; Python parsing/analysis is in-process and intended for local development, not hostile multi-tenant service use."))
    if cancel is not None and cancel.is_set():
        return replace(report, status="inconclusive", limitations=report.limitations + ("CANCELLED",))
    if source.language == "cpp":
        findings, claims, structure, versions, limitations, status = cpp.analyze(source, policy, cancel, request.dimensions)
        return replace(report, status=status, findings=findings, complexity_claims=claims if "complexity" in request.enabled_analyzers else (),
            structure=structure if "structure" in request.enabled_analyzers else (), tool_versions=report.tool_versions + versions,
            limitations=report.limitations + limitations)
    try:
        parsed = python.parse(source, policy)
        if parsed.tree is None:
            return replace(report, status="failed" if parsed.findings else "inconclusive", findings=parsed.findings,
                           limitations=report.limitations + (parsed.reason,))
        findings = quality.analyze(parsed.tree, source, policy.max_nesting) if {"quality", "numerical"} & set(request.enabled_analyzers) else ()
        if "quality" not in request.enabled_analyzers:
            findings = tuple(f for f in findings if f.rule_id == "PY.LITERAL_ZERO_DIVISOR")
        elif "numerical" not in request.enabled_analyzers:
            findings = tuple(f for f in findings if f.rule_id != "PY.LITERAL_ZERO_DIVISOR")
        claims = complexity.analyze(parsed.tree, source, request.dimensions) if "complexity" in request.enabled_analyzers else ()
        findings = tuple(sorted(parsed.findings + findings, key=lambda f: (f.range.start_line, f.range.start_column, f.rule_id)))
        if cancel is not None and cancel.is_set():
            return replace(report, status="inconclusive", limitations=report.limitations + ("CANCELLED",))
        return replace(report, findings=findings, complexity_claims=claims,
            structure=parsed.structure if "structure" in request.enabled_analyzers else (),
            status="failed" if any(f.severity == "error" for f in findings) else "completed")
    except (RecursionError, MemoryError):
        return replace(report, status="inconclusive", limitations=report.limitations + ("ANALYSIS_RESOURCE_LIMIT",))
