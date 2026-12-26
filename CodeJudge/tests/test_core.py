import ast
from dataclasses import FrozenInstanceError, replace
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from codejudge import AnalysisRequest, Policy, SourceUnit, analyze
from codejudge.analysis.cost import ONE, UNKNOWN, add, logarithm, multiply, variable
from codejudge.analysis.patterns import GRAPH, MERGE
from codejudge.benchmarking import Observation, benchmark, compare_regression, fit_growth, summarize
from codejudge.contracts import RunResult
from codejudge.generators import integer_arrays, minimize_failure
from codejudge.isolation import CapturedRun, IsolationCapability, REQUIRED_GUARANTEES
from codejudge.judging import Checker, ProblemSpec, check_output, judge
from codejudge.languages.cpp import flags_from_database, validate_flags
from codejudge.reporting import exit_code, redact, render, report_dict, validate_report
from codejudge.tooling import capture


def source(text, language="python"):
    return SourceUnit("fixture.py" if language == "python" else "fixture.cpp", language,
        hashlib.sha256(text.encode()).hexdigest(), "utf-8", text)


def report(text, **kwargs):
    return analyze(AnalysisRequest(source(text), **kwargs))


def claim(text, resource="time"):
    return next(c for c in report(text).complexity_claims if c.resource == resource)


def problem(**kwargs):
    data = {"schema_version": "1.0.0", "language": "python", "tests": [{"id": "one", "input": "1\n", "expected": "2\n"}]}
    data.update(kwargs)
    return ProblemSpec.from_dict(data)


class Algebra(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(add(ONE, ONE), ONE)
        self.assertEqual(multiply(), ONE)

    def test_product(self):
        n = variable("n")
        self.assertEqual(multiply(n, n, n).big_o(), "O(n^3)")
        self.assertEqual(multiply(n, ONE), n)

    def test_unknown_propagates(self):
        self.assertEqual(add(ONE, UNKNOWN), UNKNOWN)
        self.assertEqual(multiply(variable("n"), UNKNOWN), UNKNOWN)

    def test_deterministic_order(self):
        self.assertEqual(add(variable("n"), variable("m")).render(), "m + n")


class PythonAnalysis(unittest.TestCase):
    def test_linear(self):
        self.assertEqual(claim((ROOT / "examples/linear.py").read_text()).expression, "O(n)")

    def test_quadratic(self):
        self.assertEqual(claim((ROOT / "examples/quadratic.py").read_text()).expression, "O(n^2)")

    def test_triangular(self):
        c = claim("def f(n: int):\n for i in range(n):\n  for j in range(i):\n   pass\n")
        self.assertEqual(c.expression, "O(n^2)")
        self.assertEqual(c.confidence, "conditional_upper_bound")

    def test_nested_constant(self):
        self.assertEqual(claim("def f(n: int):\n for i in range(n):\n  for j in range(10):\n   pass\n").expression, "O(n)")

    def test_dependent_constant(self):
        self.assertEqual(claim("def f(n: int):\n for i in range(n):\n  for j in range(i, i+1):\n   pass\n").expression, "O(n)")

    def test_early_exit_is_upper_bound(self):
        self.assertEqual(claim("def f(n: int):\n for i in range(n):\n  return 1\n").expression, "O(n)")

    def test_doubling(self):
        self.assertEqual(claim("def f(n: int):\n i=1\n while i<n:\n  i*=2\n").expression, "O(log(n))")

    def test_halving(self):
        self.assertEqual(claim("def f(n: int):\n remaining=n\n while remaining>0:\n  remaining//=2\n").expression, "O(log(n))")

    def test_dimension_mutation_invalidates_bound(self):
        self.assertEqual(claim("def f(n: int):\n n*=n\n for i in range(n):\n  pass\n").status, "unknown")

    def test_mutated_bound_unknown(self):
        self.assertEqual(claim("def f(n: int):\n i=1\n while i<n:\n  n*=3\n  i*=2\n").status, "unknown")

    def test_dynamic_dispatch_unknown(self):
        self.assertEqual(claim("def f(n):\n for i in range(n):\n  callback(i)\n").status, "unknown")

    def test_shared_progress_unknown(self):
        self.assertEqual(claim("def f(n):\n j=0\n for i in range(n):\n  while j<n:\n   j+=1\n").status, "unknown")

    def test_repeated_sort(self):
        c = claim("def f(xs: list[int], n: int):\n for i in range(n):\n  xs.sort()\n")
        self.assertEqual(c.expression, "O(log(n) * n^2)")

    def test_two_dimensions(self):
        self.assertEqual(claim("def f(n: int, m: int):\n for i in range(n):\n  for j in range(m):\n   pass\n").expression, "O(m * n)")

    def test_pairwise_and_hash(self):
        a = claim((ROOT / "examples/pairwise.py").read_text())
        b = claim((ROOT / "examples/hash_set.py").read_text())
        self.assertEqual(a.expression, "O(n^2)")
        self.assertEqual(b.expression, "O(n)")
        self.assertEqual(b.case, "expected")
        self.assertTrue(any("hash" in x for x in b.assumptions))

    def test_peak_copy_storage_not_total_allocation(self):
        text = "def f(xs: list[int], n: int):\n for i in range(n):\n  copy = xs.copy()\n"
        self.assertEqual(claim(text).expression, "O(n^2)")
        self.assertEqual(claim(text, "auxiliary_space").expression, "O(n)")

    def test_retained_indexed_storage_unknown(self):
        self.assertEqual(claim("def f(xs: list[int], target, n):\n for i in range(n):\n  target[i] = xs.copy()\n").status, "unknown")

    def test_recursion_linear(self):
        c = claim("def f(n: int):\n if n<=1:\n  return 0\n return f(n-1)+1\n")
        self.assertEqual(c.expression, "O(n)")
        self.assertEqual(c.method, "restricted-recurrence-v1")

    def test_fibonacci(self):
        text = "def f(n: int):\n if n<=1:\n  return n\n return f(n-1)+f(n-2)\n"
        self.assertEqual(claim(text).expression, "O(2^(n))")
        text = text.replace("return n", "return 1")
        self.assertEqual(claim(text).expression, "O(2^(n))")
        self.assertEqual(claim(text, "auxiliary_space").expression, "O(n)")

    def test_divide_and_conquer(self):
        text = "def f(n: int):\n if n<=1:\n  return 0\n for i in range(n):\n  pass\n return f(n//2)+f(n//2)\n"
        self.assertEqual(claim(text).expression, "O(log(n) * n)")
        self.assertEqual(claim(text, "auxiliary_space").expression, "O(log(n))")

    def test_memoized_fibonacci(self):
        text = "from functools import cache\n@cache\ndef f(n: int):\n if n<=1:\n  return n\n return f(n-1)+f(n-2)\n"
        self.assertEqual(claim(text).expression, "O(n)")
        self.assertEqual(claim(text).case, "expected")
        self.assertEqual(claim(text, "auxiliary_space").expression, "O(n)")

    def test_graph_traversal_contract_and_unknown_variant(self):
        self.assertEqual(claim(GRAPH).expression, "O(E + V)")
        self.assertEqual(claim(GRAPH, "auxiliary_space").expression, "O(V)")
        self.assertEqual(claim(GRAPH.replace("stack.append(v)", "stack.append(u)")).status, "unknown")
        renamed = GRAPH.replace("adj", "edges").replace("visited", "seen")
        self.assertEqual(claim(renamed).expression, "O(E + V)")

    def test_merge_sort_contract_and_unknown_variant(self):
        self.assertEqual(claim(MERGE).expression, "O(log(n) * n)")
        self.assertEqual(claim(MERGE, "auxiliary_space").expression, "O(n)")
        self.assertEqual(claim(MERGE.replace("j += 1", "j += 0")).status, "unknown")

    def test_reference_patterns_agree_on_public_fixtures(self):
        # Execute only these developer-owned reference patterns, never an analysis target.
        namespace = {}
        exec(MERGE, namespace)
        for seed in range(10):
            xs = integer_arrays(20, seed)
            self.assertEqual(namespace["f"](xs), sorted(xs))
        exec(GRAPH, namespace)
        self.assertEqual(namespace["f"]([[1], [0, 2], [1], []], 0), [True, True, True, False])

    def test_shadowed_range(self):
        for text in ("def f(n, range):\n for i in range(n):\n  pass\n", "range = custom\ndef f(n):\n for i in range(n):\n  pass\n", "def range(n):\n return n\ndef f(n):\n for i in range(n):\n  pass\n"):
            with self.subTest(text=text):
                self.assertEqual(report(text).complexity_claims[-2].status, "unknown")

    def test_decorators_unknown(self):
        self.assertEqual(claim("@opaque\ndef f(n):\n return 1\n").status, "unknown")

    def test_binary_search_unknown(self):
        # A changing search interval needs relational dataflow, not counting the while syntax.
        self.assertEqual(claim("def f(xs, x):\n low=0\n high=len(xs)\n while low<high:\n  mid=(low+high)//2\n  if xs[mid]<x:\n   low=mid+1\n  else:\n   high=mid\n return low\n").status, "unknown")

    def test_binary_search_supported_and_adversarial(self):
        text = "def f(xs: list[int], x: int):\n low=0\n high=len(xs)\n while low<high:\n  mid=(low+high)//2\n  if xs[mid]<x:\n   low=mid+1\n  else:\n   high=mid\n return low\n"
        self.assertEqual(claim(text).expression, "O(log(n))")
        self.assertEqual(claim(text, "auxiliary_space").expression, "O(1)")
        self.assertEqual(claim(text.replace("low=mid+1", "low=low+1")).status, "unknown")

    def test_syntax(self):
        r = report("def broken(:\n pass\n")
        self.assertEqual(r.status, "failed")
        self.assertEqual(r.findings[0].rule_id, "PY.SYNTAX")

    def test_no_candidate_execution(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "marker"
            report(f"open({str(p)!r}, 'w').write('bad')\n")
            self.assertFalse(p.exists())

    def test_non_ascii_exact_range(self):
        r = report("def f():\n café = 1; 7 / 0\n")
        finding = next(f for f in r.findings if f.rule_id == "PY.LITERAL_ZERO_DIVISOR")
        self.assertEqual((finding.range.start_line, finding.range.start_column, finding.range.end_column), (1, 11, 16))

    def test_rule_catalog_examples(self):
        text = "def f(xs: list[int], n):\n text: str = ''\n unused = 2\n file = open('x')\n for i in range(n):\n  text += 'x'\n  if i in xs:\n   sorted(xs)\n  y=xs.copy()\n  z=list(xs)\n  q=xs[:]\n  length=len(xs)\n return 1\n 1/0\n"
        ids = {f.rule_id for f in report(text).findings}
        for rule in ("REPEATED_MEMBERSHIP", "REPEATED_SORT", "REPEATED_COPY", "REPEATED_ALLOCATION", "REPEATED_SLICE", "LOOP_INVARIANT_CANDIDATE", "STRING_CONCAT_LOOP", "UNUSED_BINDING", "RESOURCE_LIFETIME", "UNREACHABLE_STATEMENT", "LITERAL_ZERO_DIVISOR"):
            self.assertIn("PY." + rule, ids)

    def test_immutable(self):
        with self.assertRaises(FrozenInstanceError):
            source("pass").text = "bad"

    def test_hash_and_budget(self):
        with self.assertRaisesRegex(ValueError, "SOURCE_HASH_MISMATCH"):
            analyze(AnalysisRequest(replace(source("pass"), hash="0"*64)))
        with self.assertRaisesRegex(ValueError, "SOURCE_TOO_LARGE"):
            report("#" * 262145)
        self.assertEqual(report("x=1", policy=Policy(max_ast_nodes=1)).status, "inconclusive")

    def test_cancellation(self):
        event = threading.Event()
        event.set()
        self.assertEqual(analyze(AnalysisRequest(source("pass")), cancel=event).status, "inconclusive")


class CheckersAndJudge(unittest.TestCase):
    def test_exact(self):
        self.assertTrue(check_output(b"1\n", b"1\n", Checker("exact")))
        self.assertFalse(check_output(b"1 ", b"1", Checker("exact")))

    def test_tokens(self):
        self.assertTrue(check_output(b"1 \n 2", b"1 2", Checker("tokens")))
        self.assertFalse(check_output(b"1 2", b"1 3", Checker("tokens")))

    def test_numeric(self):
        self.assertTrue(check_output(b"1.001", b"1", Checker("numeric", .01, 0)))
        self.assertTrue(check_output(b"100.1", b"100", Checker("numeric", 0, .002)))
        self.assertFalse(check_output(b"NaN", b"NaN", Checker("numeric")))
        self.assertTrue(check_output(b"NaN", b"nan", Checker("numeric", allow_nan=True)))
        self.assertFalse(check_output(b"inf", b"inf", Checker("numeric")))
        self.assertTrue(check_output(b"inf", b"inf", Checker("numeric", allow_inf=True)))
        self.assertFalse(check_output(b"-inf", b"inf", Checker("numeric", allow_inf=True)))
        self.assertFalse(check_output(b"no", b"1", Checker("numeric")))

    def test_problem_rejects_invalid(self):
        for kwargs in ({"limits": {"time_seconds": -1}}, {"limits": {"processes": True}}, {"seed": -1}, {"tests": []}, {"checker": {"kind": "numeric"}}, {"checker": {"kind": "numeric", "absolute_tolerance": math.nan, "relative_tolerance": 0}}, {"language": "rust"}, {"unknown": 1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                problem(**kwargs)

    def test_runner_unavailable_and_authorization(self):
        s = source("pass")
        r = analyze(AnalysisRequest(s))
        self.assertEqual(judge(s, problem(), r).test_results[0].run.reason, "EXECUTION_NOT_AUTHORIZED")
        self.assertEqual(judge(s, problem(), r, authorized=True).test_results[0].run.reason, "ISOLATION_UNAVAILABLE")

    def test_controlled_runner_outcomes(self):
        # This fake is a deterministic protocol fixture, never a security boundary or measured program.
        class FixtureRunner:
            def capability(self):
                return IsolationCapability(True, "test-fixture-only", "1", REQUIRED_GUARANTEES)
            def prepare(self, source, limits, cancel=None):
                return "fixture", RunResult(self.compile_verdict)
            def run(self, artifact, data, limits, cancel=None):
                return CapturedRun(RunResult(self.verdict, output_truncated=self.truncated), self.output)
            def cleanup(self, artifact):
                self.cleaned = True
        s = source("pass")
        for verdict, output, expected, truncated, compile_verdict in (("accepted", b"2", "accepted", False, "accepted"), ("accepted", b"3", "wrong_answer", False, "accepted"), ("timeout", b"", "timeout", False, "accepted"), ("memory_limit", b"", "memory_limit", False, "accepted"), ("runtime_error", b"", "runtime_error", False, "accepted"), ("accepted", b"2", "output_limit", True, "accepted"), ("accepted", b"2", "compile_failure", False, "compile_failure"), ("infrastructure_error", b"", "infrastructure_error", False, "accepted")):
            runner = FixtureRunner()
            runner.verdict, runner.output, runner.truncated, runner.compile_verdict = verdict, output, truncated, compile_verdict
            result = judge(s, problem(), analyze(AnalysisRequest(s)), runner=runner, authorized=True)
            self.assertEqual(result.test_results[0].run.verdict, expected)
            self.assertTrue(runner.cleaned)

    def test_incomplete_isolation_refused(self):
        class BadRunner:
            def capability(self):
                return IsolationCapability(True, "fake", "1", frozenset())
        s = source("pass")
        self.assertEqual(judge(s, problem(), analyze(AnalysisRequest(s)), authorized=True, runner=BadRunner()).test_results[0].run.reason, "ISOLATION_POLICY_UNENFORCEABLE")


class BenchmarkTests(unittest.TestCase):
    def test_unavailable_metrics(self):
        s = source("pass")
        result = benchmark(s, problem(), analyze(AnalysisRequest(s)), authorized=True)
        self.assertTrue(all(m.value is None and m.reason == "ISOLATION_UNAVAILABLE" for m in result.performance))

    def test_summary_preserves_outliers_and_censoring(self):
        rows = [Observation(10, 1), Observation(10, 1), Observation(10, 100), Observation(10, None, verdict="timeout")]
        result = summarize(rows)
        self.assertEqual(result["sample_count"], 4)
        self.assertEqual(result["censored_count"], 1)
        self.assertEqual(result["median_seconds"], 1)
        self.assertFalse(result["outliers_removed"])

    def test_fits_synthetic_data_are_explicit_fixtures(self):
        # Constructed numbers test the fitter; they are not timings or reported measurements.
        rows = [Observation(n, n*n*1e-6) for n in (8, 16, 32, 64, 128)]
        result = fit_growth(rows)
        self.assertEqual(result["families"][0]["family"], "quadratic")
        self.assertEqual(result["status"], "empirical")
        self.assertEqual(fit_growth(rows[:2])["status"], "insufficient_range")

    def test_noisy_fixture(self):
        rows = [Observation(n, n*factor*1e-6) for n in (8, 16, 32, 64) for factor in (1, 10, 100)]
        self.assertTrue(fit_growth(rows)["noisy"])

    def test_generators_and_minimization(self):
        self.assertEqual(integer_arrays(10, 42), integer_arrays(10, 42))
        self.assertEqual(integer_arrays(0, 1), [])
        self.assertEqual(integer_arrays(3, 1, "duplicates"), [0, 0, 0])
        self.assertEqual(minimize_failure([1, 2, 3, 2], lambda xs: len(set(xs)) < len(xs)), [2, 2])

    def test_configurable_regression_threshold(self):
        before, after = [Observation(10, 1)], [Observation(10, 1.2)]
        self.assertEqual(compare_regression(before, after, .1)["status"], "regressed")
        self.assertEqual(compare_regression(before, after, .3)["status"], "within_threshold")
        self.assertEqual(compare_regression(before, [Observation(10, None, verdict="timeout")])["status"], "inconclusive")


class ReportsAndBoundaries(unittest.TestCase):
    def test_schema_round_trip(self):
        result = report((ROOT / "examples/quadratic.py").read_text())
        data = report_dict(result)
        self.assertEqual(json.loads(render(result, "json")), data)
        validate_report(data)
        self.assertEqual(data, report_dict(result))

    def test_golden_report(self):
        value = report_dict(analyze(AnalysisRequest(SourceUnit.from_path(ROOT / "examples/linear.py"))))
        value["tool_versions"] = [["codejudge", "0.1.0"], ["python", "<runtime>"]]
        value["environment"] = [["os", "<os>"], ["architecture", "<arch>"]]
        self.assertEqual(value, json.loads((ROOT / "tests/fixtures/linear.report.json").read_text()))

    def test_malformed_schema(self):
        good = report_dict(report("pass"))
        for key, value in (("schema_version", "2.0.0"), ("source_hash", "x"), ("findings", [{}]), ("status", "fake")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_report({**good, key: value})

    def test_redaction(self):
        text = redact("/Users/private/project/source.py token=abc sk-123456789012345")
        self.assertNotIn("/Users/", text)
        self.assertNotIn("abc", text)
        self.assertNotIn("sk-", text)

    def test_dependencies_do_not_import_athena_or_editors(self):
        for path in (ROOT / "src/codejudge").rglob("*.py"):
            tree = ast.parse(path.read_text())
            imports = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
            imports += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
            self.assertFalse(any(name.startswith(("athena.", "vscode")) for name in imports), path)
            if path.name == "reporting.py":
                self.assertFalse(any(name in {"orchestration", "languages", "analysis"} for name in imports))

    def test_schema_copies_match(self):
        for name in ("problem", "report"):
            self.assertEqual((ROOT / f"schemas/{name}.schema.json").read_bytes(), (ROOT / f"src/codejudge/schemas/{name}.schema.json").read_bytes())

    def test_environment_files_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".env"
            p.write_text("not a real credential")
            with self.assertRaisesRegex(ValueError, "ENVIRONMENT_FILE_REFUSED"):
                SourceUnit.from_path(p)
            alias = Path(d) / "alias.py"
            alias.symlink_to(p)
            with self.assertRaisesRegex(ValueError, "ENVIRONMENT_FILE_REFUSED"):
                SourceUnit.from_path(alias)

    def test_oversized_and_encoding(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "source.py"
            p.write_bytes(b"#" * 262145)
            with self.assertRaisesRegex(ValueError, "SOURCE_TOO_LARGE"):
                SourceUnit.from_path(p)
            p.write_bytes(b"# coding: ascii\n\xff")
            with self.assertRaises(ValueError):
                SourceUnit.from_path(p)


class CppAndTooling(unittest.TestCase):
    def test_untrusted_cpp_refused(self):
        result = analyze(AnalysisRequest(source("int main() { return 0; }", "cpp")))
        self.assertEqual(result.status, "inconclusive")
        self.assertIn("CPP_ISOLATION_UNAVAILABLE", result.limitations[-1])

    @unittest.skipUnless(__import__("shutil").which("clang++"), "Clang unavailable: trusted static integration skipped")
    def test_trusted_clang_ast(self):
        text = (ROOT / "examples/scan.cpp").read_text()
        result = analyze(AnalysisRequest(source(text, "cpp"), Policy(trusted_cpp=True)))
        self.assertEqual(result.status, "completed")
        self.assertTrue(any(s.kind == "loop" for s in result.structure))
        self.assertEqual(result.complexity_claims[0].expression, "O(n)")
        validate_report(report_dict(result))

    @unittest.skipUnless(__import__("shutil").which("clang++"), "Clang unavailable")
    def test_clang_complexity_fixtures(self):
        examples = [
            ("void f(int n) {for(int i=0;i<n;++i) for(int j=0;j<n;++j) {} }", "O(n^2)"),
            ("void f(int n) {for(int i=0;i<n;++i) for(int j=0;j<i;++j) {} }", "O(n^2)"),
            ("void f(int n) {for(int i=0;i<n;++i) for(int j=0;j<10;++j) {} }", "O(n)"),
            ("void f(int n) {for(int i=0;i<n;++i) for(int j=i;j<i+1;++j) {} }", "O(n)"),
            ("void g(int); void f(int n) {for(int i=0;i<n;++i) g(i);}", "unknown"),
            ("void f(int n) {while(n>0) --n;}", "unknown"),
            ("struct X {int operator+(X) const;}; int f(X a) { return a+a; }", "unknown"),
            ("#define LIMIT n\nvoid f(int n) {for(int i=0;i<LIMIT;++i) {} }", "O(n)"),
            ("template<class T> T f(T a) { return a+a; }", "unknown"),
        ]
        for text, expected in examples:
            with self.subTest(expected=expected, text=text):
                result = analyze(AnalysisRequest(source(text, "cpp"), Policy(trusted_cpp=True)))
                c = next(c for c in result.complexity_claims if c.scope == "f" and c.resource == "time")
                self.assertEqual(c.expression, expected)

    @unittest.skipUnless(__import__("shutil").which("clang++"), "Clang unavailable")
    def test_clang_advisory_rules(self):
        text = "void sort(); void f(int n) {for(int i=0;i<n;++i) {sort(); auto p=new int(1); (void)p;}}"
        result = analyze(AnalysisRequest(source(text, "cpp"), Policy(trusted_cpp=True)))
        self.assertTrue({"CPP.REPEATED_SORT", "CPP.REPEATED_ALLOCATION"} <= {f.rule_id for f in result.findings})

    @unittest.skipUnless(__import__("shutil").which("clang++"), "Clang unavailable")
    def test_malformed_clang(self):
        result = analyze(AnalysisRequest(source("int f( {", "cpp"), Policy(trusted_cpp=True)))
        self.assertEqual(result.status, "failed")
        self.assertTrue(result.findings)

    def test_compiler_flags(self):
        for flags in (("-Xclang", "-load", "evil"), ("@response",), ("-I/private",), ("-std=c++20", "-fplugin=evil")):
            with self.assertRaises(ValueError):
                validate_flags(flags)
        self.assertEqual(validate_flags(("-std=c++20",)), ("-std=c++20",))

    def test_compilation_database(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "compile_commands.json"
            p.write_text(json.dumps([{"file": "test.cpp", "arguments": ["clang++", "-std=c++20", "-c", "test.cpp"]}]))
            self.assertEqual(flags_from_database(p, "test.cpp"), ("-std=c++20",))
            p.write_text(json.dumps([{"file": "test.cpp", "command": "echo unsafe"}]))
            with self.assertRaises(ValueError):
                flags_from_database(p, "test.cpp")

    def test_tool_output_and_timeout(self):
        result = capture([sys.executable, "-c", "print('x'*1000)"], max_output=64)
        self.assertEqual(result[3], "TOOL_OUTPUT_LIMIT")
        self.assertLessEqual(len(result[1]) + len(result[2]), 64)
        self.assertEqual(capture([sys.executable, "-c", "import time; time.sleep(2)"], timeout=.05)[3], "TOOL_TIMEOUT")


class CLI(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "codejudge", *map(str, args)],
            env={"PATH": "/usr/bin:/bin:/opt/homebrew/bin", "PYTHONPATH": str(ROOT / "src")},
            capture_output=True, text=True, timeout=20)

    def test_cli_analysis(self):
        result = self.run_cli("analyze", ROOT / "examples/linear.py", "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        validate_report(json.loads(result.stdout))
        self.assertEqual(result.stderr, "")

    def test_doctor(self):
        result = self.run_cli("doctor", "--format", "json", "--require", "isolated_judge")
        self.assertEqual(result.returncode, 4)
        self.assertFalse(json.loads(result.stdout)["capabilities"]["isolated_judge"])

    def test_dynamic_fail_closed(self):
        for command in ("test", "benchmark"):
            result = self.run_cli(command, ROOT / "examples/linear.py", "--problem", ROOT / "examples/problem.json", "--authorize-execution", "--format", "json")
            self.assertEqual(result.returncode, 4)
            self.assertIn("ISOLATION_UNAVAILABLE", result.stdout)
            validate_report(json.loads(result.stdout))

    def test_invalid_cli_json(self):
        result = self.run_cli("analyze", "--bad", "--format", "json")
        self.assertEqual(result.returncode, 2)
        self.assertIn("error", json.loads(result.stdout))

    def test_exit_codes(self):
        for status, code in (("completed", 0), ("failed", 1), ("invalid_request", 2), ("infrastructure_error", 3), ("inconclusive", 4)):
            self.assertEqual(exit_code({"status": status}), code)


if __name__ == "__main__":
    unittest.main()
