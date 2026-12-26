from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from athena_knowledge import Configuration, Evidence, ImpressionEngine, KnowledgeRuntime, Scope, SkillGapEngine, Task, Taxonomy
from athena_knowledge.contracts import canonical, digest
from athena_knowledge.evidence import comparability, evidence_plan, runtime_comparison
from athena_knowledge.mathematics import Beta, Grid, discrete_kl, entropy, finite_information, log_channel, logsumexp, scores, sigmoid, softplus, wilson

SKILL = "algorithms.graph.traversal"
SORT = "algorithms.sorting"


def stamp(seconds):
    return (datetime(2000, 1, 1, tzinfo=timezone.utc)+timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")


def scope(**kwargs):
    data = dict(subject_model_id="synthetic-student", checkpoint_id="v0", subject_agent_config_id="agent-v1", evaluation_protocol_id="judge-v1", reference_distribution_id="reference-b0-v1")
    data.update(kwargs)
    return Scope(**data)


def task(i=0, **kwargs):
    data = dict(task_id=f"task-{i}", skill_ids=(SKILL,), group_id=f"group-{i}")
    data.update(kwargs)
    return Task(**data)


def event(i=0, y=1, **kwargs):
    data = dict(evidence_id=f"event-{i}", scope=scope(), task=task(i), attempt_id=f"attempt-{i}", value=y,
                outcome_status="accepted" if y == 1 else "wrong_answer", observed_at=stamp(i*10+1), received_at=stamp(i*10+2))
    data.update(kwargs)
    return Evidence(**data)


class Mathematics(unittest.TestCase):
    def test_case_a_conjugacy(self):
        initial = Beta(2, 2); first = initial.update(1); second = first.update(0)
        self.assertEqual((first.alpha, first.beta, first.mean), (3, 2, .6))
        self.assertEqual((second.alpha, second.beta, second.mean), (3, 3, .5))
        self.assertLess(second.variance, initial.variance)
        self.assertAlmostEqual(scores(.5, 1)["surprise_nats"], math.log(2))
        self.assertAlmostEqual(scores(first.mean, 0)["surprise_nats"], -math.log(.4))

    def test_beta_cdf_independent_polynomials(self):
        for x in (0, .01, .2, .5, .8, .99, 1):
            self.assertAlmostEqual(Beta(2, 2).cdf(x), 3*x*x-2*x*x*x, places=12)
            self.assertAlmostEqual(Beta(3, 2).cdf(x), 4*x**3-3*x**4, places=12)

    def test_kl_analytic_and_independent_simpson(self):
        value = Beta(3, 2).kl_from(Beta(2, 2))
        self.assertAlmostEqual(value, math.log(2)-7/12, places=12)
        n = 4000
        f = lambda q: 12*q*q*(1-q)*math.log(2*q) if 0 < q < 1 else 0
        reference = (f(0)+f(1)+4*math.fsum(f(i/n) for i in range(1, n, 2))+2*math.fsum(f(i/n) for i in range(2, n, 2)))/(3*n)
        self.assertAlmostEqual(value, reference, places=8)
        self.assertEqual(Beta().kl_from(Beta()), 0)

    def test_beta_quantiles_and_shortfall(self):
        self.assertAlmostEqual(Beta(1, 1).quantile(.025), .025, places=12)
        summary = Beta(1, 1).summary(.8)
        self.assertAlmostEqual(summary["expected_shortfall"], .8**2/2)
        self.assertEqual(Beta().summary(0)["expected_shortfall"], 0)
        self.assertAlmostEqual(Beta().summary(1)["expected_shortfall"], .5)

    def test_invalid_priors_parameters(self):
        for args in ((0, 1), (1.5, 2), (True, 1)):
            with self.assertRaises(ValueError): Beta(*args)
        with self.assertRaises(ValueError): Grid.prior(2)
        with self.assertRaises(ValueError): Configuration(prior_alpha=.5)
        with self.assertRaises(ValueError): entropy((.4, .4))

    def test_extreme_logits_and_impossible_forecast(self):
        self.assertEqual(softplus(1000), 1000)
        self.assertEqual(softplus(-1000), 0)
        self.assertTrue(all(math.isfinite(v) for v in log_channel(1e-250, 20, 1)))
        self.assertAlmostEqual(logsumexp((-10000, -10000)), -10000+math.log(2))
        self.assertEqual(scores(0, 1)["reason"], "MODEL_MISMATCH_IMPOSSIBLE_EVENT")
        self.assertIsNone(scores(0, 1)["log_loss"])

    def test_grid_convergence_to_closed_beta(self):
        errors = []
        reference = Beta(5, 3).summary(.8)
        for size in (101, 201, 401, 801):
            grid = Grid.prior(size)
            for y in (1, 1, 1, 0): grid = grid.update(y)
            value = grid.summary(.8)
            self.assertAlmostEqual(math.fsum(grid.masses), 1, places=12)
            self.assertAlmostEqual(value["mean"], reference["mean"], places=4)
            errors.append(abs(value["expected_shortfall"]-reference["expected_shortfall"]))
        self.assertLess(errors[-1], 1e-6)
        self.assertLess(errors[-1], errors[0])

    def test_zero_noise_information_and_no_revision(self):
        grid = Grid.prior()
        for _ in range(20): grid = grid.update(1)
        self.assertEqual(grid.update(0, 0, 0, .98), grid)
        self.assertAlmostEqual(grid.information(0, 0)["expected_information_nats"], 0, places=12)
        self.assertEqual(discrete_kl(grid.log_masses, grid.log_masses), 0)

    def test_case_f_independent_enumeration(self):
        a = finite_information((.5, .5), (.1, .9))
        b = finite_information((.5, .5), (.5, .5))
        h = -(.1*math.log(.1)+.9*math.log(.9))
        self.assertAlmostEqual(a["expected_information_nats"], math.log(2)-h, places=12)
        self.assertAlmostEqual(a["expected_information_nats"], .3680642071684971, places=12)
        self.assertAlmostEqual(b["expected_information_nats"], 0, places=12)
        self.assertAlmostEqual(a["predictive_entropy_nats"], b["predictive_entropy_nats"], places=12)

    def test_long_sequence_invariants(self):
        grid = Grid.prior(101)
        for i in range(2000): grid = grid.update(int(i%7 != 0), .5, .8, .98)
        self.assertAlmostEqual(math.fsum(grid.masses), 1, places=11)
        self.assertTrue(all(math.isfinite(x) for x in grid.log_masses))
        self.assertTrue(0 <= grid.summary(.8)["gap_probability"] <= 1)

    def test_wilson_reference(self):
        interval = wilson(0, 10)
        self.assertAlmostEqual(interval[0], 0, places=12)
        self.assertAlmostEqual(interval[1], .2775327998628892, places=12)
        self.assertIsNone(wilson(0, 0))


class EvidenceRules(unittest.TestCase):
    def test_finite_and_unit_validation(self):
        for bad in (math.nan, math.inf, -1):
            with self.assertRaises(ValueError): event(value=bad)
        with self.assertRaises(ValueError): event(value=.5)
        with self.assertRaises(ValueError): event(unit="seconds")
        with self.assertRaises(ValueError): event(scope=scope(metric_id="runtime"), value=0, unit="seconds")

    def test_missing_censored_invalid_does_not_update(self):
        engine = ImpressionEngine()
        initial = engine.get_state(scope(), SKILL)["distribution"]
        for i, kwargs in enumerate(({"value": None, "outcome_status": "timeout"}, {"outcome_status": "infrastructure_error"}, {"verification_status": "unknown"}, {"outcome_status": "invalid_spec"})):
            records = engine.observe(event(i, **kwargs))
            self.assertTrue(all(not r["eligible_for_update"] for r in records))
        self.assertEqual(initial, engine.get_state(scope(), SKILL)["distribution"])

    def test_duplicate_and_conflicting_ids(self):
        engine = ImpressionEngine(); evidence = event()
        first = engine.observe(evidence)
        self.assertEqual(engine.observe(evidence), first)
        self.assertEqual(engine.get_state(scope(), SKILL)["distribution"]["alpha"], 3)
        with self.assertRaises(ValueError): engine.observe(replace(evidence, value=0, outcome_status="wrong_answer"))

    def test_case_c_raw_and_unknown(self):
        engine = SkillGapEngine()
        for i, y in enumerate((1, 1, 1, 0, 0)): engine.observe(event(i, y))
        for i in range(5, 10): engine.observe(event(i, task=task(i, skill_ids=(SORT,))))
        rows = {row["skill_id"]: row for row in engine.assess(scope(), {SKILL: .8, SORT: .8})["skills"]}
        self.assertAlmostEqual(rows[SKILL]["raw_reference"]["point_gap"], .2)
        self.assertEqual(rows[SORT]["raw_reference"]["point_gap"], 0)
        self.assertTrue(all(p["status"] != "likely_meeting_target" for p in rows[SORT]["policies"]))
        other = engine.assess(scope(subject_model_id="unassessed"), {SKILL: .8})["skills"][0]
        self.assertIsNone(other["raw_reference"]["mean"])
        self.assertEqual(other["policies"][0]["status"], "unassessed")

    def test_repeated_problem_not_twenty_independent_tasks(self):
        engine = SkillGapEngine()
        for i in range(20): engine.observe(event(i, task=task(0)))
        row = engine.assess(scope())["skills"][0]
        self.assertEqual(row["raw_attempts"], 20)
        self.assertEqual(row["effective_observations"], 1)
        engine.observe(event(21))
        self.assertEqual(engine.assess(scope())["skills"][0]["effective_observations"], 2)

    def test_multiskill_neutral(self):
        engine = SkillGapEngine(); engine.observe(event(task=task(skill_ids=(SKILL, SORT))))
        for row in engine.assess(scope())["skills"]: self.assertEqual(row["effective_observations"], 0)

    def test_case_d_anchored_difficulty_and_wrong_labels(self):
        easy, hard, wrong = Grid.prior(), Grid.prior(), Grid.prior()
        for i in range(160):
            y = i%2
            easy = easy.update(y, 0); hard = hard.update(y, 1.5); wrong = wrong.update(y, -1.5)
        self.assertAlmostEqual(easy.mean, .5, places=2)
        self.assertLess(abs(hard.mean-sigmoid(1.5)), .03)
        self.assertGreater(abs(wrong.mean-sigmoid(1.5)), .5)

    def test_case_e_distinct_diagnostics(self):
        engine = SkillGapEngine()
        timed = event(y=0, outcome_status="timeout")
        proof = replace(timed, complexity_claims_json='[{"status":"proven","expression":"O(n^2)"}]')
        self.assertNotEqual(engine.diagnose(timed)[0]["kind"], engine.diagnose(proof)[0]["kind"])
        self.assertIn("environment", engine.diagnose(event(outcome_status="unavailable", value=None))[0]["kind"])
        self.assertTrue(any("efficiency_not_assessed" in r["kind"] for r in engine.diagnose(event(y=0))))

    def test_case_g_runtime_comparability(self):
        context = {k: "same" for k in ("task_definition", "protocol", "generation_limits", "agent_configuration", "hardware_snapshot_id", "compiler_flags", "runtime_version", "input_size", "workload", "measurement_scope", "execution_conditions")}
        result = runtime_comparison(.1, .15, context, context)
        self.assertAlmostEqual(result["residual_seconds"], .05)
        self.assertAlmostEqual(result["log_ratio"], math.log(1.5))
        self.assertIsNone(result["surprise"])
        self.assertEqual(comparability(context, {**context, "input_size": "different"}, "runtime")["status"], "not_comparable")
        self.assertIsNone(runtime_comparison(.1, None, context, context, "timeout")["log_ratio"])

    def test_model_checkpoint_and_hardware_isolation(self):
        engine = SkillGapEngine(); engine.observe(event())
        for changed in (scope(checkpoint_id="v1"), scope(subject_model_id="other"), scope(hardware_snapshot_id="different-host")):
            self.assertEqual(engine.assess(changed)["skills"][0]["effective_observations"], 0)

    def test_targets_do_not_mutate_state(self):
        engine = SkillGapEngine(); engine.observe(event())
        before = canonical(engine.serialize())
        engine.assess(scope(), {SKILL: .8}); engine.assess(scope(), {SKILL: .2})
        self.assertEqual(before, canonical(engine.serialize()))

    def test_assessment_costs_noise_and_no_mutation(self):
        engine = SkillGapEngine(); before = canonical(engine.serialize())
        pool = [task(0, signal_probability=0), task(1, signal_probability=.9), task(2, signal_probability=1, cost=100), task(3, cost=0)]
        result = engine.propose_assessment(scope(), pool, 100)
        self.assertEqual(result["chosen"]["task_id"], "task-1")
        self.assertEqual(before, canonical(engine.serialize()))
        self.assertEqual(engine.propose_assessment(scope(), pool, 0)["status"], "no_action")
        self.assertEqual(engine.propose_assessment(scope(), [task(split="protected_test")], 10)["status"], "no_action")
        self.assertTrue(any("UNKNOWN_OR_ZERO_COST" in e["reasons"] for e in result["excluded"]))

    def test_selection_ties_and_seeded_random(self):
        engine = SkillGapEngine(); pool = [task(2), task(1)]
        self.assertEqual(engine.propose_assessment(scope(), pool, 2)["chosen"]["task_id"], "task-1")
        a = engine.propose_assessment(scope(), pool, 2, policy="random_v1", seed=42)
        self.assertEqual(a, engine.propose_assessment(scope(), pool, 2, policy="random_v1", seed=42))


class Persistence(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.path = Path(self.temp.name)/"ledger.sqlite3"; self.time = [stamp(0)]
        self.runtime = KnowledgeRuntime(self.path, clock=lambda: self.time[0])

    def tearDown(self):
        self.runtime.close(); self.temp.cleanup()

    def register(self, e): self.runtime.register_task_mapping(e.task)

    def test_committed_forecasts_case_a_and_replay(self):
        e1, e2 = event(), event(1, 0)
        self.register(e1); self.runtime.predict(e1.scope, e1.task, e1.attempt_id); self.runtime.ingest(e1)
        first = self.runtime.get_impression(e1.evidence_id)["impressions"][0]
        self.assertAlmostEqual(first["scores"]["surprise_nats"], math.log(2))
        self.time[0] = stamp(10); self.register(e2); self.runtime.predict(e2.scope, e2.task, e2.attempt_id); self.runtime.ingest(e2)
        second = self.runtime.get_impression(e2.evidence_id)["impressions"][0]
        self.assertAlmostEqual(second["scores"]["surprise_nats"], -math.log(.4))
        self.assertTrue(self.runtime.replay()["matches_persisted"])

    def test_future_or_uncommitted_forecast_not_scored(self):
        e = event(); self.register(e); self.time[0] = stamp(2)
        self.runtime.predict(e.scope, e.task, e.attempt_id); self.runtime.ingest(e)
        item = self.runtime.get_impression(e.evidence_id)["impressions"][0]
        self.assertIsNone(item["scores"])
        self.assertEqual(item["forecast_reason"], "FORECAST_NOT_BEFORE_OBSERVATION")
        with self.assertRaises(ValueError): self.runtime.predict(e.scope, e.task, e.attempt_id)

    def test_duplicate_conflict_and_restart(self):
        e = event(); self.register(e); self.runtime.ingest(e)
        before = canonical(self.runtime.snapshot())
        self.assertEqual(self.runtime.ingest(e)["status"], "duplicate")
        with self.assertRaises(ValueError): self.runtime.ingest(replace(e, value=0, outcome_status="wrong_answer"))
        self.assertEqual(before, canonical(self.runtime.snapshot()))
        with KnowledgeRuntime(self.path) as restarted: self.assertTrue(restarted.replay()["matches_persisted"])

    def test_corrected_evidence_replaces_effect_and_preserves_history(self):
        e = event(y=0); self.register(e); self.runtime.ingest(e)
        fixed = replace(e, evidence_id="corrected", value=1, outcome_status="accepted", parent_ids=(e.evidence_id,), supersedes=e.evidence_id, received_at=stamp(5))
        self.runtime.ingest(fixed)
        profile = self.runtime.profile(e.scope)["skills"][0]
        self.assertEqual(profile["effective_observations"], 1)
        self.assertEqual(profile["policies"][0]["posterior"]["alpha"], 3)
        self.assertEqual(self.runtime.get_impression(e.evidence_id)["status"], "superseded")
        self.assertTrue(self.runtime.replay()["matches_persisted"])
        self.assertEqual(len([r for r in self.runtime.events() if r["kind"] == "evidence"]), 2)

    def test_rollback_case_h(self):
        e = event(); self.register(e)
        before = canonical(self.runtime.snapshot()); count = len(self.runtime.events())
        with self.assertRaises(RuntimeError): self.runtime.ingest(e, failpoint=True)
        self.assertEqual(len(self.runtime.events()), count)
        self.assertEqual(before, canonical(self.runtime.snapshot()))
        self.runtime.ingest(e)
        self.assertTrue(self.runtime.replay()["matches_persisted"])

    def test_protected_lineage_and_license_case_i(self):
        allowed = event(training_export_eligible=True, license_status="permitted", content_hash=digest("licensed-synthetic-source"))
        unknown = event(1, training_export_eligible=True)
        protected = event(2, task=task(2, split="protected_test"), training_export_eligible=True, license_status="permitted")
        derived = event(3, parent_ids=(protected.evidence_id,), training_export_eligible=True, license_status="permitted")
        for e in (allowed, unknown, protected, derived): self.register(e); self.runtime.ingest(e)
        self.assertEqual([r["evidence_id"] for r in self.runtime.export()["records"]], [allowed.evidence_id])
        self.assertEqual(self.runtime.profile(scope())["skills"][0]["effective_observations"], 2)
        self.assertEqual(self.runtime.get_impression(protected.evidence_id)["status"], "restricted_audit_only")
        self.assertTrue(self.runtime.replay()["matches_persisted"])

    def test_late_protected_content_retracts_prior_adaptation(self):
        content = "a"*64
        e = event(content_hash=content); self.register(e); self.runtime.ingest(e)
        p = event(1, task=task(1, split="protected_test"), content_hash=content); self.register(p); self.runtime.ingest(p)
        self.assertEqual(self.runtime.profile(scope())["skills"][0]["effective_observations"], 0)
        self.assertTrue(self.runtime.replay()["matches_persisted"])

    def test_transitive_dependence_bridge_reduces_effective_count(self):
        a, b = event(), event(1)
        for e in (a, b): self.register(e); self.runtime.ingest(e)
        merged = event(2, parent_ids=(a.evidence_id, b.evidence_id))
        self.register(merged); self.runtime.ingest(merged)
        self.assertEqual(self.runtime.profile(scope())["skills"][0]["effective_observations"], 1)
        self.assertTrue(self.runtime.replay()["matches_persisted"])

    def test_sql_append_only(self):
        self.runtime.register_task_mapping(task())
        with self.assertRaises(sqlite3.IntegrityError): self.runtime.connection.execute("DELETE FROM events")

    def test_missing_dependencies_and_zero_data(self):
        with self.assertRaises(ValueError): self.runtime.ingest(event())
        rejected = self.runtime.connection.execute("SELECT reason,input_hash FROM rejections").fetchall()
        self.assertEqual(len(rejected), 1)
        self.assertTrue(rejected[0][0].isupper())
        self.assertEqual(len(rejected[0][1]), 64)
        self.assertFalse(any(row["kind"] == "evidence" for row in self.runtime.events()))
        profile = self.runtime.profile(scope(), {SKILL: .8})
        self.assertEqual(profile["skills"][0]["policies"][0]["status"], "unassessed")
        with self.assertRaises(ValueError): self.runtime.ingest(event(parent_ids=("absent",)))


if __name__ == "__main__": unittest.main()
