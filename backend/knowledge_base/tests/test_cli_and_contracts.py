from dataclasses import asdict, replace
import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from athena_knowledge import Configuration, Evidence, ImpressionEngine, Scope, SkillGapEngine, Task
from athena_knowledge.contracts import canonical
from athena_knowledge.demo import demo
from athena_knowledge.schema import validate
from athena_knowledge.simulation import ForecastPolicy, manifest, run_forecast, run_assessment
from test_engines import event, scope, task, SKILL


def cli(*args):
    return subprocess.run([sys.executable, "-m", "athena_knowledge", *map(str, args)],
        env={"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(ROOT)}, capture_output=True, text=True, timeout=20)


class Interfaces(unittest.TestCase):
    def test_engines_and_error_json(self):
        result = cli("engines")
        self.assertEqual(result.returncode, 0)
        self.assertFalse(json.loads(result.stdout)["requires_model"])
        self.assertEqual(result.stderr, "")
        bad = cli("unknown-command")
        self.assertEqual(bad.returncode, 2)
        self.assertEqual(json.loads(bad.stdout)["error"]["code"], "INVALID_ARGUMENTS")

    def test_json_versions_and_safe_defaults(self):
        data = event().to_dict(); del data["schema_version"]
        with self.assertRaises(ValueError): Evidence.from_dict(data)
        data = event().to_dict(); del data["verification_status"]; del data["adaptation_eligible"]
        decoded = Evidence.from_dict(data)
        self.assertEqual(decoded.verification_status, "unknown")
        self.assertFalse(decoded.adaptation_eligible)
        t = Task.from_dict({"task_id": "x", "group_id": "x", "skill_ids": [SKILL]})
        self.assertEqual(t.mapping_source, "inferred")
        self.assertFalse(t.approved)

    def test_all_five_schemas_on_real_demo_records(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)/"demo"
            result = demo(output)
            self.assertTrue(result["replay_matches"])
            data = json.loads((output/"demo.json").read_text())
            from athena_knowledge import KnowledgeRuntime
            with KnowledgeRuntime(output/"ledger.sqlite3") as runtime:
                events = runtime.events()
                evidence = next(e["payload"] for e in events if e["kind"] == "evidence")
                forecast = next(e["payload"] for e in events if e["kind"] == "expectation")
            values = {"evidence": evidence, "expectation": forecast, "impression": data["trace"][0]["revision"],
                      "skill-profile": data["profile"], "assessment-proposal": data["proposal"]}
            for name, value in values.items():
                with self.subTest(schema=name): validate(value, json.loads((ROOT/f"schemas/{name}.schema.json").read_text()))

    def test_cli_persistence_profile_and_history_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            d = Path(directory); database = d/"state.sqlite3"; s, t, e = d/"scope.json", d/"task.json", d/"evidence.json"
            s.write_text(canonical(asdict(scope()))); t.write_text(canonical(asdict(task()))); e.write_text(canonical(event().to_dict()))
            commands = [("task-register", t), ("predict", "--scope", s, "--task", t, "--attempt", "attempt-0"), ("ingest", e),
                        ("impression", "event-0"), ("state", "--scope", s, "--skill", SKILL), ("profile", "--scope", s),
                        ("history", "--scope", s, "--skill", SKILL), ("replay",), ("export",)]
            for command in commands:
                result = cli("--state", database, *command)
                self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
                json.loads(result.stdout)
            self.assertTrue(json.loads(cli("--state", database, "replay").stdout)["matches_persisted"])

    def test_cli_demo_and_existing_output_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)/"demo"
            self.assertEqual(cli("demo", "--output", out).returncode, 0)
            second = cli("demo", "--output", out)
            self.assertEqual(second.returncode, 2)
            self.assertIn("PRESERVED", second.stdout)

    def test_continuous_metric_is_not_a_bernoulli(self):
        s = scope(metric_id="runtime", hardware_snapshot_id="fixture-hw")
        engine = ImpressionEngine()
        forecast = engine.predict(s, task())
        self.assertEqual(forecast["prediction"]["type"], "unavailable")
        evidence = event(scope=s, value=.15, unit="seconds")
        records = engine.observe(evidence)
        self.assertTrue(all(record["prior"] is None and not record["eligible_for_update"] for record in records))
        with self.assertRaises(ValueError): SkillGapEngine().assess(s)

    def test_unknown_targets_and_unregistered_states(self):
        with self.assertRaises(ValueError): SkillGapEngine().assess(scope(), {"not-a-skill": .8})
        with self.assertRaises(ValueError): ImpressionEngine().predict(scope(reference_distribution_id="other"), task())

    def test_frozen_manifest_and_policy_cannot_access_latent_truth(self):
        self.assertEqual(json.loads((ROOT/"experiments/protocol-v1.json").read_text()), manifest())
        policy = ForecastPolicy("grid_noise_v1")
        self.assertFalse(any("truth" in key or "definition" in key for key in policy.__dict__))
        with self.assertRaises(TypeError): ForecastPolicy("grid_noise_v1", manifest())

    def test_development_noisy_tv_and_common_score_mask(self):
        m = manifest()
        information = run_assessment(m, 1, "noisy_tv", "information_per_cost_v1")
        entropy = run_assessment(m, 1, "noisy_tv", "predictive_entropy_v1")
        self.assertEqual(information["noise_only_selected"], 0)
        self.assertEqual(entropy["noise_only_selected"], 12)
        a = run_forecast(m, 1, "correlated_repeats", "beta_naive_v1")
        b = run_forecast(m, 1, "correlated_repeats", "beta_uncapped_v1")
        self.assertEqual(a["scored_independent_groups"], b["scored_independent_groups"])
        self.assertEqual(a["scored_independent_groups"], 12)


if __name__ == "__main__": unittest.main()
