"""Synthetic-only controlled observations and comparisons. Policies never receive latent truth."""
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import platform
import random
import statistics
import sys
import time
from .contracts import Configuration, Scope, Task, VERSION, canonical, digest, read_json
from .mathematics import Beta, Grid, discrete_kl, scores, sigmoid
from .skill_gap import SkillGapEngine

SKILLS = ("algorithms.graph.traversal", "algorithms.sorting", "algorithms.binary_search")
MODELS = ("empirical_add_one_v1", "beta_naive_v1", "beta_uncapped_v1", "grid_difficulty_v1", "grid_noise_v1", "grid_discount_v1")
SCENARIOS = ("stationary", "imbalanced", "heterogeneous_difficulty", "wrong_difficulty", "contaminated", "correlated_repeats", "drift")


def manifest():
    return {"schema_version": VERSION, "mode": "synthetic", "experiment_id": "learning-v1", "seeds": list(range(1001, 1011)), "development_seeds": [1, 2, 3],
        "grid_size": 101, "engine_default_grid_size": 201, "prior_alpha": 2, "prior_beta": 2, "discount": .98,
        "forecast_models": list(MODELS), "scenarios": list(SCENARIOS), "events_per_stream": 60,
        "ground_truth_reference_probabilities": [.35, .8, .55], "drift_after_event": 30,
        "drift_reference_probabilities": [.8, .25, .55], "target": .8, "minimum_evidence": 5, "decision_probability": .95,
        "assessment_scenarios": ["balanced", "noisy_tv", "cost_tradeoff"],
        "selection_policies": ["random_v1", "largest_uncertainty_v1", "predictive_entropy_v1", "information_per_cost_v1"],
        "assessment_budget": 12, "maximum_assessments": 36, "cost_unit": "assessment", "max_seconds": 180,
        "metrics": ["prequential_brier", "prequential_log_loss", "calibration_bins", "reference_probability_error", "interval_coverage", "false_gap", "missed_gap", "abstention", "information", "independent_groups", "cpu_wall_seconds"],
        "decision_condition": "At least five independent skill observations and posterior gap probability >=.95 or <=.05; operational interval-width abstention is reported separately.",
        "score_mask": "First occurrence of each skill/group, identical across policies; repeated-attempt scores remain raw diagnostics only.",
        "acceptance": {"finite_probabilities": True, "no_failed_runs": True, "replay_and_analytic_tests_required": True,
                       "superiority_required": False, "neural_improvement_claim": False},
        "comparison_notes": ["Beta/add-one baselines ignore difficulty/noise; estimand mismatch is explicit in heterogeneous/noisy scenarios.",
            "grid_difficulty and grid_noise share grid, prior and anchored difficulties; their difference ablates the supplied contamination channel.",
            "beta_uncapped is an intentionally dependence-unaware negative control.",
            "grid_discount versus grid_noise ablates geometric discounting; only the drift simulator changes student ground truth.",
            "Final seeds are fixed before running; no parameter tuning against these results."]}


def uniform_key(*parts):
    value = hashlib.sha256(canonical(parts).encode()).digest()
    return (int.from_bytes(value[:8], "big") >> 11)/2**53


class SyntheticEnvironment:
    def __init__(self, definition, seed, scenario):
        self._definition, self._seed, self._scenario = definition, seed, scenario

    def reference_truth(self, skill, step=0):
        changed = self._scenario == "drift" and step >= self._definition["drift_after_event"]
        values = self._definition["drift_reference_probabilities" if changed else "ground_truth_reference_probabilities"]
        return values[SKILLS.index(skill)]

    def observation(self, task, step=0, actual_difficulty=None):
        truth = self.reference_truth(task.skill_ids[0], step)
        difficulty = task.difficulty or 0.0 if actual_difficulty is None else actual_difficulty
        signal = sigmoid(math.log(truth)-math.log1p(-truth)-difficulty)
        probability = task.signal_probability*signal+(1-task.signal_probability)*.5
        value = int(uniform_key(self._seed, self._scenario, task.group_id) < probability)
        return value


class ForecastPolicy:
    """A numerical observer; latent truth/future outcomes are not constructor or update arguments."""
    def __init__(self, policy, *, grid_size=101, discount=.98):
        self.policy, self.grid_size, self.discount, self.states, self.groups = policy, grid_size, discount, {}, set()

    def state(self, skill):
        if skill not in self.states:
            self.states[skill] = Beta(1, 1) if self.policy == "empirical_add_one_v1" else Beta() if self.policy.startswith("beta") else Grid.prior(self.grid_size)
        return self.states[skill]

    def predict(self, task):
        state = self.state(task.skill_ids[0])
        return state.mean if isinstance(state, Beta) else state.predict(task.difficulty or 0, 1 if self.policy == "grid_difficulty_v1" else task.signal_probability)

    def observe(self, task, value):
        skill = task.skill_ids[0]; key = skill+":"+task.group_id
        if key in self.groups and self.policy != "beta_uncapped_v1": return 0.0, False
        self.groups.add(key); state = self.state(skill)
        if isinstance(state, Beta): post = state.update(value); gain = post.kl_from(state)
        else:
            post = state.update(value, task.difficulty or 0, 1 if self.policy == "grid_difficulty_v1" else task.signal_probability,
                self.discount if self.policy == "grid_discount_v1" else 1)
            gain = discrete_kl(post.log_masses, state.log_masses)
        self.states[skill] = post
        return gain, True


def forecast_stream(definition, seed, scenario):
    observations = []
    for i in range(definition["events_per_stream"]):
        group = i//5 if scenario == "correlated_repeats" else i
        skill = SKILLS[(group if scenario == "correlated_repeats" else i//10 if scenario == "imbalanced" else i)%3]
        if scenario == "imbalanced" and i < 42: skill = SKILLS[1]
        actual = (-1.5, 0, 1.5)[i%3] if scenario in {"heterogeneous_difficulty", "wrong_difficulty"} else 0
        reported = -actual if scenario == "wrong_difficulty" else actual
        reliability = (.25, .75)[i%2] if scenario == "contaminated" else 1.0
        t = Task(f"task-{i}", (skill,), f"group-{group}", mapping_source="synthetic", difficulty=reported,
                 difficulty_anchor_id="synthetic-anchor-v1", signal_probability=reliability)
        observations.append((t, actual))
    return observations


def summarize_intervals(policy, environment, definition, effective, step):
    result = []
    for skill in SKILLS:
        state = policy.state(skill); summary = state.summary(definition["target"])
        truth = environment.reference_truth(skill, step)
        n = effective.get(skill, 0)
        status = "insufficient_evidence" if n < definition["minimum_evidence"] else "likely_below_target" if summary["gap_probability"] >= definition["decision_probability"] else "likely_meeting_target" if 1-summary["gap_probability"] >= definition["decision_probability"] else "inconclusive"
        result.append({"skill_id": skill, "reference_truth_for_evaluator_only": truth, "posterior_mean": summary["mean"],
                       "absolute_error": abs(summary["mean"]-truth), "interval": summary["credible_interval"],
                       "covered": summary["credible_interval"][0] <= truth <= summary["credible_interval"][1], "status": status,
                       "false_gap": status == "likely_below_target" and truth >= definition["target"],
                       "missed_gap": status != "likely_below_target" and truth < definition["target"], "effective_groups": n})
    return result


def run_forecast(definition, seed, scenario, policy_name):
    start = time.perf_counter(); environment = SyntheticEnvironment(definition, seed, scenario); policy = ForecastPolicy(policy_name, grid_size=definition["grid_size"], discount=definition["discount"])
    raw, bins, effective = [], [{"count": 0, "prediction_sum": 0.0, "outcome_sum": 0} for _ in range(10)], {}
    score_groups, first_decision, adaptation_delay, after_change = set(), {}, {}, {}
    for i, (t, actual) in enumerate(forecast_stream(definition, seed, scenario)):
        p = policy.predict(t)  # committed numerical forecast precedes obtaining the simulated response
        y = environment.observation(t, i, actual)
        score = scores(p, y); gain, used = policy.observe(t, y)
        if used: effective[t.skill_ids[0]] = effective.get(t.skill_ids[0], 0)+1
        evaluation_key = t.skill_ids[0]+":"+t.group_id
        score_eligible = evaluation_key not in score_groups
        score_groups.add(evaluation_key)
        if score_eligible:
            bin_ = bins[min(9, int(p*10))]; bin_["count"] += 1; bin_["prediction_sum"] += p; bin_["outcome_sum"] += y
        if used:
            skill, state = t.skill_ids[0], policy.state(t.skill_ids[0])
            n = effective[skill]
            if n >= definition["minimum_evidence"] and skill not in first_decision:
                probability = state.cdf(definition["target"]) if isinstance(state, Beta) else state.summary(definition["target"])["gap_probability"]
                if probability >= .95 or probability <= .05: first_decision[skill] = {"raw_observations": i+1, "independent_skill_observations": n}
            if scenario == "drift" and i >= definition["drift_after_event"]:
                after_change[skill] = after_change.get(skill, 0)+1
                old, new = definition["ground_truth_reference_probabilities"][SKILLS.index(skill)], environment.reference_truth(skill, i)
                if old != new and skill not in adaptation_delay and abs(state.mean-new) < abs(state.mean-old): adaptation_delay[skill] = after_change[skill]
        raw.append({"event": i, "task_id": t.task_id, "group_id": t.group_id, "skill_id": t.skill_ids[0], "difficulty": t.difficulty,
                    "signal_probability": t.signal_probability, "prediction": p, "observed_outcome": y, "used": used, "score_eligible": score_eligible, **score, "realized_information_nats": gain})
    intervals = summarize_intervals(policy, environment, definition, effective, definition["events_per_stream"]-1)
    return {"mode": "synthetic", "study": "forecast", "scenario": scenario, "seed": seed, "policy": policy_name,
            "brier": statistics.mean(row["brier"] for row in raw if row["score_eligible"]), "log_loss": statistics.mean(row["log_loss"] for row in raw if row["score_eligible"] and row["log_loss"] is not None),
            "scored_independent_groups": sum(row["score_eligible"] for row in raw), "raw_attempt_brier": statistics.mean(row["brier"] for row in raw),
            "first_decision": first_decision, "adaptation_delay_independent_skill_observations": adaptation_delay,
            "change_alarm_metrics": {"value": None, "reason": "NO_CHANGE_DETECTOR_IMPLEMENTED"},
            "mean_absolute_reference_error": statistics.mean(row["absolute_error"] for row in intervals),
            "interval_coverage": statistics.mean(row["covered"] for row in intervals), "false_gap_rate": statistics.mean(row["false_gap"] for row in intervals),
            "missed_gap_rate": statistics.mean(row["missed_gap"] for row in intervals), "abstention_rate": statistics.mean(row["status"] in {"insufficient_evidence", "inconclusive"} for row in intervals),
            "effective_groups": sum(effective.values()), "wall_seconds": time.perf_counter()-start,
            "state_bytes": len(canonical({skill: asdict(policy.state(skill)) for skill in SKILLS}).encode()),
            "estimand_warning": "Unconditioned Beta baselines estimate observed label rates; coverage against reference truth is misspecification sensitivity outside clean b=0/r=1 tasks." if policy_name.startswith(("beta", "empirical")) and scenario in {"heterogeneous_difficulty", "wrong_difficulty", "contaminated"} else None,
            "profiles": intervals, "calibration_bins": bins, "raw_observations": raw, "status": "completed"}


def assessment_pool(scenario):
    pool = []
    for k, skill in enumerate(SKILLS):
        for i in range(8):
            moderate = scenario == "cost_tradeoff" and i%2 == 0
            pool.append(Task(f"signal-{k}-{i}", (skill,), f"signal-{k}-{i}", mapping_source="synthetic", difficulty=0,
                difficulty_anchor_id="synthetic-anchor-v1", signal_probability=.6 if moderate else 1.0, cost=1 if moderate or scenario != "cost_tradeoff" else 4))
    if scenario in {"noisy_tv", "cost_tradeoff"}:
        pool.extend(Task(f"a-noise-{i}", (SKILLS[i%3],), f"noise-{i}", mapping_source="synthetic", difficulty=0,
            difficulty_anchor_id="synthetic-anchor-v1", signal_probability=0, cost=.2 if scenario == "cost_tradeoff" else 1) for i in range(12))
    return pool


def run_assessment(definition, seed, scenario, selection):
    start = time.perf_counter(); environment = SyntheticEnvironment(definition, seed, "assessment-"+scenario)
    engine = SkillGapEngine(Configuration(grid_size=definition["grid_size"]))
    s = Scope("synthetic-student", "fixture-v0", "fixed-tools-v1", "synthetic-v1", "reference-b0-v1", difficulty_anchor_id="synthetic-anchor-v1")
    budget, raw, pool = float(definition["assessment_budget"]), [], assessment_pool(scenario)
    for step in range(definition["maximum_assessments"]):
        proposal = engine.propose_assessment(s, pool, budget, policy=selection, seed=seed+step)
        if proposal["status"] != "proposed": break
        chosen = proposal["chosen"]; t = next(t for t in pool if t.task_id == chosen["task_id"])
        p = engine.get_distribution(s, t.skill_ids[0], "grid_noise_v1").predict(t.difficulty or 0, t.signal_probability)
        outcome = environment.observation(t, step)
        # Shared normalized evidence, no hidden truth passed to either engine.
        from .contracts import Evidence
        evidence = Evidence(f"assessment-{step}", s, t, f"attempt-{step}", outcome, "accepted" if outcome else "wrong_answer",
                            "2000-01-01T00:00:01Z", "2000-01-01T00:00:02Z")
        before = engine.get_distribution(s, t.skill_ids[0], "grid_noise_v1")
        engine.observe(evidence, reasons=())
        after = engine.get_distribution(s, t.skill_ids[0], "grid_noise_v1")
        budget -= t.cost
        raw.append({"step": step, "task_id": t.task_id, "skill_id": t.skill_ids[0], "signal_probability": t.signal_probability,
                    "cost": t.cost, "prediction": p, "outcome": outcome, "expected_information_nats": chosen["expected_information_nats"],
                    "realized_information_nats": discrete_kl(after.log_masses, before.log_masses), "budget_remaining": budget})
    profiles = engine.assess(s, {skill: definition["target"] for skill in SKILLS})
    errors, cover = [], []
    for row in profiles["skills"]:
        summary = next(p["posterior"] for p in row["policies"] if p["policy"] == "grid_noise_v1")
        truth = environment.reference_truth(row["skill_id"])
        errors.append(abs(summary["mean"]-truth)); cover.append(summary["credible_interval"][0] <= truth <= summary["credible_interval"][1])
    return {"mode": "synthetic", "study": "assessment", "scenario": scenario, "seed": seed, "policy": selection, "status": "completed",
            "cost": definition["assessment_budget"]-budget, "observations": len(raw), "noise_only_selected": sum(row["signal_probability"] == 0 for row in raw),
            "mean_absolute_reference_error": statistics.mean(errors), "interval_coverage": statistics.mean(cover),
            "expected_information_nats": sum(row["expected_information_nats"] for row in raw), "wall_seconds": time.perf_counter()-start,
            "raw_observations": raw, "profile": profiles}


def bootstrap_interval(values, seed=0):
    if not values: return None
    rng = random.Random(seed)
    means = sorted(statistics.mean(rng.choices(values, k=len(values))) for _ in range(1000))
    return [means[24], means[974]]


def aggregate(runs):
    groups = {}
    for run in runs:
        groups.setdefault((run["study"], run["scenario"], run["policy"]), []).append(run)
    rows = []
    metrics = ("brier", "log_loss", "mean_absolute_reference_error", "interval_coverage", "false_gap_rate", "missed_gap_rate", "abstention_rate", "wall_seconds", "noise_only_selected", "cost", "expected_information_nats")
    for (study, scenario, policy), records in sorted(groups.items()):
        row = {"study": study, "scenario": scenario, "policy": policy, "runs": len(records), "metrics": {}}
        for metric in metrics:
            values = [r[metric] for r in records if r.get("status") == "completed" and metric in r]
            if values: row["metrics"][metric] = {"mean": statistics.mean(values), "median": statistics.median(values), "seed_bootstrap_95_interval": bootstrap_interval(values), "n": len(values)}
        rows.append(row)
    return rows


def paired_comparisons(runs):
    indexed = {(r["study"], r["scenario"], r["policy"], r["seed"]): r for r in runs if r["status"] == "completed"}
    result = []
    comparisons = {"forecast": [("grid_noise_v1", "beta_naive_v1"), ("grid_noise_v1", "grid_difficulty_v1"), ("grid_discount_v1", "grid_noise_v1"), ("beta_uncapped_v1", "beta_naive_v1")],
                   "assessment": [("information_per_cost_v1", "random_v1"), ("information_per_cost_v1", "predictive_entropy_v1"), ("information_per_cost_v1", "largest_uncertainty_v1")]}
    for study in comparisons:
        scenarios = sorted({r["scenario"] for r in runs if r["study"] == study})
        for scenario in scenarios:
            for candidate, reference in comparisons[study]:
                for metric in ("brier", "mean_absolute_reference_error", "interval_coverage", "noise_only_selected", "expected_information_nats", "wall_seconds"):
                    pairs = [(seed, indexed[(study, scenario, candidate, seed)][metric]-indexed[(study, scenario, reference, seed)][metric])
                        for seed in sorted({r["seed"] for r in runs}) if (study, scenario, candidate, seed) in indexed and (study, scenario, reference, seed) in indexed
                        and metric in indexed[(study, scenario, candidate, seed)] and metric in indexed[(study, scenario, reference, seed)]]
                    if pairs:
                        values = [value for _, value in pairs]
                        result.append({"study": study, "scenario": scenario, "candidate": candidate, "reference": reference, "metric": metric,
                            "difference_direction": "candidate_minus_reference", "seed_differences": pairs, "mean_difference": statistics.mean(values), "seed_bootstrap_95_interval": bootstrap_interval(values), "n": len(values)})
    return result


def run_experiments(definition, output, *, max_seconds=None, cancel=None):
    if definition != manifest(): raise ValueError("MANIFEST_DIFFERS_FROM_FROZEN_V1_PROTOCOL")
    output = Path(output)
    maximum = definition["max_seconds"] if max_seconds is None else max_seconds
    if type(maximum) not in {int, float} or not math.isfinite(maximum) or not 1 <= maximum <= 600: raise ValueError("INVALID_EXPERIMENT_BUDGET")
    output.mkdir(parents=True, exist_ok=False)
    # Persist the full protocol before evaluating any held-out seed.
    (output/"manifest.json").write_text(json.dumps(definition, indent=2)+"\n")
    protocol_hash = digest(definition)
    start = time.perf_counter(); runs = []; aborted = False; stop_reason = None
    with (output/"raw_runs.jsonl").open("w") as stream:
        jobs = [("forecast", scenario, seed, policy) for scenario in definition["scenarios"] for seed in definition["seeds"] for policy in definition["forecast_models"]]
        jobs += [("assessment", scenario, seed, policy) for scenario in definition["assessment_scenarios"] for seed in definition["seeds"] for policy in definition["selection_policies"]]
        for study, scenario, seed, policy in jobs:
            if time.perf_counter()-start > maximum or cancel is not None and cancel():
                aborted = True; stop_reason = "CANCELLED" if cancel is not None and cancel() else "WALL_BUDGET_EXHAUSTED"; break
            try: run = run_forecast(definition, seed, scenario, policy) if study == "forecast" else run_assessment(definition, seed, scenario, policy)
            except (ValueError, ArithmeticError) as error:
                run = {"mode": "synthetic", "study": study, "scenario": scenario, "seed": seed, "policy": policy, "status": "failed", "reason": type(error).__name__}
            stream.write(canonical(run)+"\n"); stream.flush(); runs.append(run)
            if len(runs)%30 == 0: print(f"Synthetic comparisons completed: {len(runs)}/{len(jobs)}", file=sys.stderr)
    summary = {"schema_version": VERSION, "mode": "synthetic", "protocol_hash": protocol_hash, "status": "budget_or_cancellation_stop" if aborted else "completed",
        "completed_runs": sum(r["status"] == "completed" for r in runs), "failed_runs": sum(r["status"] == "failed" for r in runs), "planned_runs": len(jobs),
        "elapsed_seconds": time.perf_counter()-start, "python": platform.python_version(), "os": platform.system(), "architecture": platform.machine(),
        "summary": aggregate(runs), "paired_comparisons": paired_comparisons(runs), "stop_reason": stop_reason,
        "limitations": ["Synthetic numerical observations, not executed coding tasks or improved neural models.",
          "Ten seeds per scenario; bootstrap intervals resample independent seeds, are approximate, and are not significance claims.",
          "Context-unaware baselines have an explicit estimand mismatch outside clean uniform tasks; matched grid ablations isolate additional metadata assumptions."]}
    loop_seconds = summary["elapsed_seconds"]
    summary["elapsed_seconds"] = time.perf_counter()-start
    summary["comparison_loop_seconds"] = loop_seconds
    summary["aggregation_seconds"] = summary["elapsed_seconds"]-loop_seconds
    (output/"summary.json").write_text(json.dumps(summary, indent=2)+"\n")
    return summary
