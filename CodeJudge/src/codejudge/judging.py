"""Trusted fixture validation and checker semantics, independent of execution."""
from dataclasses import dataclass, replace
import math
from .contracts import Metric, RunResult, TestResult
from .isolation import UnavailableRunner, isolation_reason


@dataclass(frozen=True)
class Limits:
    time_seconds: float = 1.0
    memory_bytes: int = 134217728
    output_bytes: int = 65536
    processes: int = 16


@dataclass(frozen=True)
class Fixture:
    id: str
    input: bytes
    expected: bytes


@dataclass(frozen=True)
class Checker:
    kind: str = "tokens"
    absolute_tolerance: float = 0.0
    relative_tolerance: float = 0.0
    allow_nan: bool = False
    allow_inf: bool = False


@dataclass(frozen=True)
class ProblemSpec:
    language: str
    tests: tuple[Fixture, ...]
    checker: Checker = Checker()
    limits: Limits = Limits()
    seed: int = 0
    dimensions: tuple[tuple[str, int], ...] = ()
    constraints: tuple[str, ...] = ()
    complexity_target: str | None = None

    def validated(self):
        """Validate even direct library construction before invoking an adapter."""
        from dataclasses import asdict
        try:
            data = {"schema_version": "1.0.0", "language": self.language,
                "tests": [{"id": t.id, "input": t.input.decode("utf-8"), "expected": t.expected.decode("utf-8")} for t in self.tests],
                "checker": asdict(self.checker), "limits": asdict(self.limits), "seed": self.seed,
                "dimensions": dict(self.dimensions), "constraints": list(self.constraints), "complexity_target": self.complexity_target}
            return type(self).from_dict(data)
        except (AttributeError, TypeError, UnicodeError) as error:
            raise ValueError("INVALID_PROBLEM_CONTRACT") from error

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or set(data) - {"schema_version", "language", "tests", "checker", "limits", "seed", "dimensions", "constraints", "complexity_target"}:
            raise ValueError("INVALID_PROBLEM_FIELDS")
        if data.get("schema_version") != "1.0.0" or data.get("language") not in {"python", "cpp"}:
            raise ValueError("INVALID_PROBLEM_VERSION_OR_LANGUAGE")
        raw_tests = data.get("tests")
        if not isinstance(raw_tests, list) or not 1 <= len(raw_tests) <= 256:
            raise ValueError("INVALID_TEST_COUNT")
        fixtures = []
        ids = set()
        for item in raw_tests:
            if not isinstance(item, dict) or set(item) != {"id", "input", "expected"} or not all(isinstance(item[k], str) for k in item):
                raise ValueError("INVALID_FIXTURE")
            if not item["id"] or len(item["id"]) > 64 or item["id"] in ids:
                raise ValueError("INVALID_FIXTURE_ID")
            ids.add(item["id"])
            incoming, expected = item["input"].encode(), item["expected"].encode()
            if max(len(incoming), len(expected)) > 65536:
                raise ValueError("FIXTURE_TOO_LARGE")
            fixtures.append(Fixture(item["id"], incoming, expected))
        if sum(len(t.input) + len(t.expected) for t in fixtures) > 1048576:
            raise ValueError("FIXTURES_TOO_LARGE")
        c = data.get("checker", {"kind": "tokens"})
        if not isinstance(c, dict) or set(c) - {"kind", "absolute_tolerance", "relative_tolerance", "allow_nan", "allow_inf"}:
            raise ValueError("INVALID_CHECKER")
        if c.get("kind") not in {"exact", "tokens", "numeric", "custom"}:
            raise ValueError("INVALID_CHECKER_KIND")
        for key in ("absolute_tolerance", "relative_tolerance"):
            if key in c and (type(c[key]) not in {int, float} or not math.isfinite(c[key]) or c[key] < 0):
                raise ValueError("INVALID_NUMERIC_TOLERANCE")
        if c["kind"] == "numeric" and not {"absolute_tolerance", "relative_tolerance"} <= set(c):
            raise ValueError("NUMERIC_TOLERANCES_REQUIRED")
        if any(type(c[k]) is not bool for k in ("allow_nan", "allow_inf") if k in c):
            raise ValueError("INVALID_NONFINITE_POLICY")
        limits = data.get("limits", {})
        if not isinstance(limits, dict) or set(limits) - {"time_seconds", "memory_bytes", "output_bytes", "processes"}:
            raise ValueError("INVALID_LIMITS")
        for key, value in limits.items():
            if key == "time_seconds":
                if type(value) not in {int, float} or not math.isfinite(value) or not 0 < value <= 60:
                    raise ValueError("INVALID_TIME_LIMIT")
            elif type(value) is not int or not 0 < value <= {"memory_bytes": 2147483648, "output_bytes": 1048576, "processes": 64}[key]:
                raise ValueError("INVALID_RESOURCE_LIMIT")
        seed = data.get("seed", 0)
        if type(seed) is not int or not 0 <= seed < 2**32:
            raise ValueError("INVALID_SEED")
        dimensions = data.get("dimensions", {})
        if not isinstance(dimensions, dict) or len(dimensions) > 8 or any(not isinstance(k, str) or not k.isidentifier() or type(v) is not int or v < 0 for k, v in dimensions.items()):
            raise ValueError("INVALID_DIMENSIONS")
        constraints = data.get("constraints", [])
        target = data.get("complexity_target")
        if not isinstance(constraints, list) or any(not isinstance(c, str) or len(c) > 256 for c in constraints) or len(constraints) > 32:
            raise ValueError("INVALID_CONSTRAINTS")
        if target is not None and (not isinstance(target, str) or len(target) > 128):
            raise ValueError("INVALID_COMPLEXITY_TARGET")
        return cls(data["language"], tuple(fixtures), Checker(**c), Limits(**limits), seed,
                   tuple(sorted(dimensions.items())), tuple(constraints), target)


def check_output(actual, expected, checker):
    if checker.kind == "exact":
        return actual == expected
    if checker.kind == "tokens":
        return actual.split() == expected.split()
    if checker.kind != "numeric":
        raise ValueError("CUSTOM_CHECKER_UNAVAILABLE")
    left, right = actual.split(), expected.split()
    if len(left) != len(right):
        return False
    try:
        for a, b in zip(left, right):
            x, y = float(a), float(b)
            if math.isnan(x) or math.isnan(y):
                if not (checker.allow_nan and math.isnan(x) and math.isnan(y)):
                    return False
            elif math.isinf(x) or math.isinf(y):
                if not (checker.allow_inf and x == y):
                    return False
            elif not math.isclose(x, y, rel_tol=checker.relative_tolerance, abs_tol=checker.absolute_tolerance):
                return False
    except (ValueError, OverflowError):
        return False
    return True


def judge(source, problem, report, *, authorized=False, runner=None, cancel=None):
    problem = problem.validated()
    if source.language != problem.language:
        raise ValueError("PROBLEM_LANGUAGE_MISMATCH")
    runner = runner or UnavailableRunner()
    reason = "EXECUTION_NOT_AUTHORIZED" if not authorized else isolation_reason(runner)
    if problem.checker.kind == "custom":
        reason = "CUSTOM_CHECKER_UNAVAILABLE"
    if reason:
        results = tuple(TestResult(t.id, RunResult("inconclusive", reason=reason), problem.checker.kind) for t in problem.tests)
        return replace(report, status="inconclusive", test_results=results,
                       limitations=report.limitations + (reason,))
    results = []
    # Runner implementations are trusted operator-provided adapters, never candidate-selected commands.
    artifact = None
    try:
        artifact, compiled = runner.prepare(source, problem.limits, cancel=cancel)
        for fixture in problem.tests:
            if compiled.verdict != "accepted":
                result = compiled
            elif cancel is not None and cancel.is_set():
                result = RunResult("inconclusive", reason="CANCELLED")
            else:
                captured = runner.run(artifact, fixture.input, problem.limits, cancel=cancel)
                result = captured.result
                if result.output_truncated or len(captured.stdout) > problem.limits.output_bytes:
                    result = replace(result, verdict="output_limit", output_truncated=True)
                elif result.verdict == "accepted":
                    result = replace(result, verdict="accepted" if check_output(captured.stdout, fixture.expected, problem.checker) else "wrong_answer")
            results.append(TestResult(fixture.id, result, problem.checker.kind))
    except Exception:
        results.extend(TestResult(t.id, RunResult("infrastructure_error", reason="RUNNER_PROTOCOL_ERROR"), problem.checker.kind) for t in problem.tests[len(results):])
    finally:
        if artifact is not None:
            try:
                runner.cleanup(artifact)
            except Exception:
                results.append(TestResult("runner-cleanup", RunResult("infrastructure_error", reason="RUNNER_CLEANUP_FAILED"), problem.checker.kind))
    verdicts = {r.run.verdict for r in results}
    status = "infrastructure_error" if "infrastructure_error" in verdicts else "inconclusive" if "inconclusive" in verdicts else "failed" if verdicts - {"accepted"} else "completed"
    limitations = report.limitations + ("Passing finite fixtures is not a proof of correctness.",)
    if problem.complexity_target:
        # No implemented analyzer supplies a formal incompatibility proof, so this gate cannot pass or fail.
        status = "inconclusive" if status == "completed" else status
        limitations += ("COMPLEXITY_GATE_INCONCLUSIVE: inferred/empirical bounds cannot establish a mandatory complexity verdict.",)
    return replace(report, status=status, test_results=tuple(results), limitations=limitations)
