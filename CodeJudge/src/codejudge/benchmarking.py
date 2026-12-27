"""Statistics on actual observations; never turn curve fits into proofs."""
from dataclasses import asdict, dataclass, replace
import math
import platform
import statistics
import time
from .contracts import Metric
from .isolation import UnavailableRunner, isolation_reason


@dataclass(frozen=True)
class Observation:
    size: int
    wall_seconds: float | None
    cpu_seconds: float | None = None
    peak_memory_bytes: int | None = None
    verdict: str = "accepted"


def summarize(observations):
    rows = tuple(observations)
    values = [x.wall_seconds for x in rows if x.verdict == "accepted" and x.wall_seconds is not None and math.isfinite(x.wall_seconds) and x.wall_seconds >= 0]
    return {"sample_count": len(rows), "uncensored_count": len(values), "censored_count": len(rows) - len(values),
            "median_seconds": statistics.median(values) if values else None,
            "median_absolute_deviation_seconds": statistics.median(abs(x - statistics.median(values)) for x in values) if values else None,
            "raw_observations": [asdict(x) for x in rows],
            "outliers_removed": False}


def fit_growth(observations):
    rows = [x for x in observations if x.verdict == "accepted" and x.wall_seconds is not None and math.isfinite(x.wall_seconds) and x.wall_seconds > 0 and x.size > 1]
    sizes = sorted({x.size for x in rows})
    limitations = ["Empirical fits are not asymptotic proofs; finite ranges cannot identify all competing functions.", "Least-squares nonnegative scale plus intercept; normalized RMS residuals retain all uncensored samples."]
    if len(sizes) < 4 or sizes[-1] / sizes[0] < 8:
        return {"status": "insufficient_range", "families": [], "limitations": limitations}
    families = {"constant": lambda n: 1, "log": math.log2, "linear": lambda n: n,
                "n_log_n": lambda n: n * math.log2(n), "quadratic": lambda n: n*n, "cubic": lambda n: n*n*n}
    fits = []
    ys = [r.wall_seconds for r in rows]
    y_mean = statistics.mean(ys)
    for name, function in families.items():
        xs = [function(r.size) for r in rows]
        x_mean = statistics.mean(xs)
        variance = sum((x - x_mean)**2 for x in xs)
        slope = sum((x - x_mean)*(y - y_mean) for x, y in zip(xs, ys))/variance if variance else 0.0
        intercept = y_mean - slope*x_mean
        candidates = [(0.0, y_mean), (max(0.0, sum(x*y for x, y in zip(xs, ys))/sum(x*x for x in xs)), 0.0)]
        if slope >= 0 and intercept >= 0:
            candidates.append((slope, intercept))
        slope, intercept = min(candidates, key=lambda pair: sum((y-(pair[1]+pair[0]*x))**2 for x, y in zip(xs, ys)))
        residual = math.sqrt(statistics.mean((y - (intercept + slope*x))**2 for x, y in zip(xs, ys))) / y_mean
        fits.append({"family": name, "scale": slope, "intercept_seconds": intercept, "normalized_rms": residual})
    fits.sort(key=lambda f: (f["normalized_rms"], f["family"]))
    ambiguity = len(fits) > 1 and fits[1]["normalized_rms"] - fits[0]["normalized_rms"] < 0.05
    overhead = fits[0]["intercept_seconds"] > y_mean * .5
    groups = [[r.wall_seconds for r in rows if r.size == size] for size in sizes]
    noise = any(len(g) > 1 and statistics.pstdev(g) > statistics.mean(g)*.2 for g in groups)
    return {"status": "empirical", "families": fits, "ambiguous": ambiguity, "overhead_dominant": overhead,
            "noisy": noise, "limitations": limitations + (["Too few repetitions to estimate measurement noise."] if any(len(g) < 2 for g in groups) else [])}


def benchmark(source, problem, report, *, authorized=False, runner=None, repetitions=3, warmups=1, max_budget_seconds=30, cancel=None):
    problem = problem.validated()
    if source.language != problem.language:
        raise ValueError("PROBLEM_LANGUAGE_MISMATCH")
    if type(repetitions) is not int or not 1 <= repetitions <= 100 or type(warmups) is not int or not 0 <= warmups <= 10:
        raise ValueError("INVALID_BENCHMARK_REPETITIONS")
    if type(max_budget_seconds) not in {int, float} or not math.isfinite(max_budget_seconds) or not 0 < max_budget_seconds <= 300:
        raise ValueError("INVALID_BENCHMARK_BUDGET")
    # Configured fixture workloads have fixed dimensions; no fabricated scaling sweep.
    runner = runner or UnavailableRunner()
    reason = "EXECUTION_NOT_AUTHORIZED" if not authorized else isolation_reason(runner)
    if reason:
        return replace(report, status="inconclusive", performance=tuple(Metric(name, None, unit, "isolated-runner", "unavailable", reason) for name, unit in (("wall_time", "seconds"), ("cpu_time", "seconds"), ("peak_rss", "bytes"))),
            unsupported_metrics=("allocation_count", "cache_misses", "branch_misses", "empirical_scaling"), limitations=report.limitations + (reason, "No benchmark program was executed; no timing samples exist."))
    if (report.source_hash != source.hash or report.language != source.language or report.status != "completed" or
        not report.test_results or any(t.run.verdict != "accepted" for t in report.test_results)):
        return replace(report, status="inconclusive", performance=(),
                       limitations=report.limitations + ("CORRECTNESS_REQUIRED_BEFORE_BENCHMARK",))
    # An operator adapter must supply the budget-enforcing measurement operation. No host execution path exists here.
    if not hasattr(runner, "benchmark"):
        return replace(report, status="inconclusive", limitations=report.limitations + ("RUNNER_BENCHMARK_UNAVAILABLE",))
    return runner.benchmark(source, problem, report, repetitions=repetitions, warmups=warmups,
                            max_budget_seconds=max_budget_seconds, cancel=cancel)


def compare_regression(baseline, candidate, threshold_relative=.1):
    if type(threshold_relative) not in {float, int} or not math.isfinite(threshold_relative) or threshold_relative < 0:
        raise ValueError("INVALID_REGRESSION_THRESHOLD")
    before, after = summarize(baseline), summarize(candidate)
    left, right = before["median_seconds"], after["median_seconds"]
    return {"status": "inconclusive" if left is None or right is None or left == 0 or before["censored_count"] or after["censored_count"] else "regressed" if right > left*(1+threshold_relative) else "within_threshold",
            "threshold_relative": threshold_relative, "baseline": before, "candidate": after,
            "limitation": "Compare identical inputs and environments; this advisory threshold is separate from correctness."}
