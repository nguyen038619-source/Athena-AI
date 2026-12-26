"""Clang JSON AST adapter. Host parsing is permitted only for explicitly trusted source."""
import json
from pathlib import Path
import re
import shutil
import tempfile
from ..contracts import ComplexityClaim, Explanation, Finding, SourceRange, Structure
from ..tooling import capture


def validate_flags(flags):
    allowed = {"-std=c++11", "-std=c++14", "-std=c++17", "-std=c++20", "-std=c++23"}
    if len(flags) != 1 or flags[0] not in allowed:
        raise ValueError("UNSAFE_COMPILER_ARGUMENTS")
    return tuple(flags)


def flags_from_database(path, source):
    """Read JSON metadata only; never interpret command strings or invoke a build."""
    p = Path(path)
    if any(name == ".env" or name.startswith(".env.") for name in (p.name, p.resolve().name)):
        raise ValueError("ENVIRONMENT_FILE_REFUSED")
    if p.stat().st_size > 1048576:
        raise ValueError("COMPILATION_DATABASE_TOO_LARGE")
    data = json.loads(p.read_text())
    if not isinstance(data, list):
        raise ValueError("INVALID_COMPILATION_DATABASE")
    matches = [r for r in data if isinstance(r, dict) and Path(str(r.get("file", ""))).name == Path(source).name]
    if len(matches) != 1 or not isinstance(matches[0].get("arguments"), list):
        raise ValueError("COMPILATION_DATABASE_REQUIRES_UNAMBIGUOUS_ARGUMENT_ARRAY")
    arguments = matches[0]["arguments"]
    if len(arguments) < 2 or any(not isinstance(x, str) for x in arguments):
        raise ValueError("INVALID_COMPILATION_DATABASE")
    # Only the executable, source, -c and a single approved language standard are accepted.
    flags = [x for x in arguments[1:] if x not in {"-c", str(matches[0]["file"])}]
    return validate_flags(tuple(flags))


def children(node):
    return [n for n in node.get("inner", ()) if isinstance(n, dict) and n.get("kind")]


def walk(node):
    yield node
    for child in children(node):
        yield from walk(child)


def location(node, text):
    raw = node.get("range", {})
    def position(value, end=False):
        value = value.get("expansionLoc", value)
        offset = value.get("offset", 0) + (value.get("tokLen", 0) if end else 0)
        prefix = text.encode("utf-8")[:offset].decode("utf-8", errors="ignore")
        return prefix.count("\n"), len(prefix.rsplit("\n", 1)[-1])
    start = position(raw.get("begin", {}))
    end = position(raw.get("end", {}), True)
    return SourceRange(*start, *end)


def analyze(source, policy, cancel=None, dimensions=("n", "m", "V", "E", "k")):
    validate_flags(policy.compile_flags)
    if not policy.trusted_cpp:
        return (), (), (), (), ("CPP_ISOLATION_UNAVAILABLE: untrusted C++ parsing/compilation is disabled; --trusted-source is for operator-reviewed source only.",), "inconclusive"
    compiler = shutil.which("clang++")
    if not compiler:
        return (), (), (), (), ("CLANG_UNAVAILABLE",), "inconclusive"
    _, version, _, reason = capture([compiler, "--version"], timeout=3, max_output=8192, cancel=cancel)
    versions = (("clang", version.decode(errors="replace").splitlines()[0] if version else "unavailable"),)
    if reason:
        return (), (), (), versions, (reason,), "inconclusive"
    # Trusted-only mode, no codegen, no build scripts, no user include roots or plugins.
    with tempfile.TemporaryDirectory(prefix="codejudge-clang-") as directory:
        path = Path(directory) / "source.cpp"
        path.write_text(source.text, encoding="utf-8")
        arguments = [compiler, "-x", "c++", *policy.compile_flags, "-fsyntax-only", "-fno-modules", "-nostdinc", "-nostdinc++",
            "-Wall", "-Wextra", "-Wconversion", "-Wshadow", "-Wunreachable-code", "-fno-color-diagnostics", "-ferror-limit=20", "-Xclang", "-ast-dump=json", str(path)]
        code, output, diagnostics, reason = capture(arguments, cwd=directory, timeout=10, cancel=cancel)
    findings = []
    for line in diagnostics.decode(errors="replace").splitlines():
        # This regex parses the compiler's diagnostic protocol, never C++ source semantics.
        match = re.match(r".*source\.cpp:(\d+):(\d+): (warning|error|fatal error): (.*)", line)
        if match:
            row, col, severity, message = match.groups()
            # Avoid reflecting source text/absolute include paths in a shared report.
            category = "correctness"
            rule = "CPP.COMPILER_ERROR" if "error" in severity else "CPP.COMPILER_WARNING"
            if "division by zero" in message:
                rule = "CPP.ZERO_DIVISOR"
            elif "precision" in message or "conversion" in message:
                rule = "CPP.NARROWING"
            elif "overflow" in message:
                rule = "CPP.POTENTIAL_OVERFLOW"
            line = source.text.splitlines()[int(row)-1] if int(row) <= len(source.text.splitlines()) else ""
            column = len(line.encode("utf-8")[:int(col)-1].decode("utf-8", errors="ignore"))
            findings.append(Finding(rule, "error" if "error" in severity else "warning", category,
                "Clang " + severity + " (" + rule + ")", SourceRange(int(row) - 1, column, int(row) - 1, column+1),
                ("Clang diagnostic at this location; compiler flags are restricted.",),
                ("Compiler diagnostics are not formal verification; raw diagnostics are omitted to avoid leaking paths or source secrets.",), "Inspect this source location with the same compiler."))
    if reason:
        return tuple(findings), (), (), versions, (reason,), "inconclusive"
    if code != 0:
        return tuple(findings), (), (), versions, ("CLANG_PARSE_FAILED; standard headers are intentionally unavailable in trusted host mode.",), "failed"
    try:
        tree = json.loads(output)
        nodes = list(walk(tree))
    except (ValueError, RecursionError):
        return tuple(findings), (), (), versions, ("CLANG_AST_INVALID",), "inconclusive"
    if len(nodes) > policy.max_ast_nodes:
        return tuple(findings), (), (), versions, ("AST_BUDGET_EXCEEDED",), "inconclusive"
    structures, claims = [], []
    def suggestions(node, loops=0):
        kind = node.get("kind", "")
        nested = loops + (1 if kind in {"ForStmt", "WhileStmt", "DoStmt", "CXXForRangeStmt"} else 0)
        rule, message = None, None
        if nested > policy.max_nesting and kind in {"ForStmt", "WhileStmt", "DoStmt", "CXXForRangeStmt"}:
            rule, message = "CPP.EXCESSIVE_NESTING", "Loop nesting exceeds the advisory threshold"
        if kind == "CXXNewExpr":
            rule, message = ("CPP.REPEATED_ALLOCATION", "Dynamic allocation occurs inside iteration") if loops else ("CPP.RESOURCE_LIFETIME", "Inspect ownership and release of this raw allocation")
        if loops and kind == "CXXConstructExpr" and "const " in node.get("ctorType", {}).get("qualType", "") and "&" in node.get("ctorType", {}).get("qualType", ""):
            rule, message = "CPP.REPEATED_COPY", "A possible copy construction occurs inside iteration"
        if loops and kind in {"CallExpr", "CXXMemberCallExpr"}:
            names = {n.get("referencedDecl", {}).get("name") or n.get("name") for n in walk(node) if n.get("kind") in {"DeclRefExpr", "MemberExpr"}}
            if names & {"sort", "stable_sort"}:
                rule, message = "CPP.REPEATED_SORT", "A sort-named callable occurs inside iteration"
            elif names & {"find", "find_if", "search"}:
                rule, message = "CPP.REPEATED_SEARCH", "A search-named callable occurs inside iteration"
        if rule:
            findings.append(Finding(rule, "information" if "NESTING" in rule else "warning", "maintainability" if "NESTING" in rule else "optimization" if loops else "correctness", message, location(node, source.text),
                ("Clang AST node " + kind,), ("Potential issue only. Custom call semantics, RAII/ownership transfer, necessary allocation and small inputs can invalidate an optimization suggestion.",), "Inspect resolved types, ownership and call contracts."))
        for child in children(node):
            suggestions(child, nested)
    suggestions(tree)
    for node in nodes:
        kind = node.get("kind")
        if kind in {"FunctionDecl", "CXXMethodDecl"} and any(c.get("kind") == "CompoundStmt" for c in children(node)):
            name = node.get("name", "anonymous")
            structures.append(Structure("function", name, "translation-unit", location(node, source.text)))
            from ..analysis.cpp_complexity import analyze_function
            claims.extend(analyze_function(node, source.text, dimensions, location))
        elif kind in {"ForStmt", "WhileStmt", "DoStmt", "CXXForRangeStmt", "CallExpr", "CXXMemberCallExpr", "CXXNewExpr"}:
            normalized = "loop" if "Stmt" in kind else "allocation" if kind == "CXXNewExpr" else "call"
            structures.append(Structure(normalized, kind, "translation-unit", location(node, source.text)))
    return tuple(sorted(findings, key=lambda f: (f.range.start_line, f.range.start_column, f.rule_id))), tuple(claims), tuple(structures), versions, ("Trusted-source host parsing is not an isolation boundary. Standard include search paths are disabled. C++ cost inference covers scalar counted loops only; aliases and full dataflow are unavailable.",), "completed"
