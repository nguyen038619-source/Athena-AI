"""Pipeline wiring on labeled fixtures: routes, dry run, controller lifecycle and promotion."""
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from training_lab.cli import dry_run, fixture_init
from training_lab.contracts import fingerprint, read
from training_lab.dataset_fixtures import development_tasks, student_cases
from training_lab.model_artifacts import resolve_controller
from training_lab.runtime import train
from training_lab.service import route
from training_lab.storage import atomic
from training_lab.supervisor import Supervisor

P = "/v1/training-lab"
# Trusted owned references, used only here to check that the suite's expected outputs are right.
REFERENCES = {
    "dev-digit_sum": "print(sum(map(int,input())))",
    "dev-prime_check": "n=int(input());print('PRIME' if n>1 and all(n%i for i in range(2,n)) else 'OTHER')",
    "dev-power_mod": "b,e,m=map(int,input().split());print(pow(b,e,m))",
    "dev-word_count": "print(len(input().split()))",
    "dev-swap_case": "print(input().swapcase())",
    "dev-maximum_gap": "v=sorted(map(int,input().split()));print(max(b-a for a,b in zip(v,v[1:])))",
    "dev-second_largest": "print(sorted(set(map(int,input().split())))[-2])",
    "dev-most_frequent": "v=list(map(int,input().split()));print(min(v,key=lambda x:(-v.count(x),x)))"}


class DevelopmentSuite(unittest.TestCase):
    def test_expected_outputs_match_references(self):
        for task in development_tasks():
            for case in task["problem"]["tests"]:
                out = subprocess.run([sys.executable, "-I", "-c", REFERENCES[task["id"]]], input=case["input"], capture_output=True, text=True, timeout=10)
                self.assertEqual(out.stdout, case["expected"], task["id"]+"/"+case["id"])

    def test_development_is_disjoint_from_training_and_sealed_tasks(self):
        tasks, cases = development_tasks(), student_cases()
        self.assertFalse({t["family"] for t in tasks} & {c["family"] for c in cases})
        self.assertFalse({t["prompt"] for t in tasks} & {c["prompt"] for c in cases})
        trained = {s for c in cases if c["split"] == "train" for s in c["skill_ids"]}
        self.assertTrue({s for t in tasks for s in t["skill_ids"]} <= trained)


class TargetConfigs(unittest.TestCase):
    def test_templates_validate_and_control_matches_treatment(self):
        from training_lab.contracts import config
        from training_lab.controller_training import controller_config
        folder = Path(__file__).resolve().parents[1]/"configs"
        for name in ("controller-smoke", "controller-study"):
            body = read(folder/(name+".json")); controller_config(body["config"], body["controller_id"], "local_peft")
        treatment, control = config(read(folder/"student-athena.json")), config(read(folder/"student-control.json"))
        self.assertEqual(treatment.pop("teacher_id"), "controller-base"); control.pop("teacher_id", None)
        self.assertEqual(treatment, control)
        self.assertGreaterEqual(control["budget"]["max_samples"], 2*len(development_tasks()))


class DryRun(unittest.TestCase):
    def test_reaches_owner_approval_without_any_optimizer_step(self):
        with tempfile.TemporaryDirectory() as temp:
            result = dry_run(Path(temp).resolve()/"workspace")
            self.assertEqual(result["status"], "stopped_at_owner_approval")
            self.assertEqual(result["optimizer_steps"], 0)
            self.assertFalse(result["production_training_started"])
            self.assertFalse(list(Path(temp).rglob("candidate/adapter")))


class PipelineRoutes(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name).resolve(); fixture_init(self.root)
        self.lab = Supervisor(self.root/"state", self.root/"models", self.root/"data", self.root/"evaluation")
        for ident, role in (("fixture-student", "student"), ("fixture-controller", "controller")):
            self.lab.register(dict(read(self.root/"register.json"), model_id=ident, role=role))

    def tearDown(self): self.lab.close(); self.lab.store.db.close(); self.temp.cleanup()
    def post(self, path, body=None): return route(self.lab, "POST", P+path, body or {})
    def get(self, path): return route(self.lab, "GET", P+path, {})

    def wait(self, study, states):
        deadline = time.monotonic()+60
        while time.monotonic() < deadline:
            status = self.get("/controller/"+study)[1]
            if status["state"] in states and not self.lab.active: return status
            time.sleep(.02)
        self.fail("controller study stuck in "+status["state"]+" "+str(status["error"]))

    def prepared(self, small=False):
        self.assertEqual(self.post("/datasets/prepare", {"fixture_tokenizer": True})[0], 200)
        dataset, diagnostics = "prepared/controller/export.json", "prepared/controller_diagnostics.json"
        if small:  # A slice of the real records: the pure-Python fixture model is slow on the full set.
            data, suite = read(self.root/"data"/dataset), read(self.root/"evaluation"/diagnostics)
            rows = [[r for r in data["records"] if r["split"] == split][:count] for split, count in (("train", 2), ("validation", 1))]
            dataset = diagnostics = "small.json"
            atomic(self.root/"data/small.json", dict(data, records=rows[0]+rows[1]))
            atomic(self.root/"evaluation/small.json", dict(suite, tasks=suite["tasks"][:2]))
        return self.post("/controller/prepare", {"controller_id": "fixture-controller", "dataset": dataset,
            "diagnostics": diagnostics, "config": {"mode": "fixture", "hyperparameters": {"steps": 1, "sequence_length": 2048},
            "budget": {"max_samples": 32, "max_tokens": 65536}}})[1]

    def test_prepared_dataset_validates_and_unknown_paths_stay_404(self):
        self.prepared()
        qa = self.post("/datasets/validate", {"path": "prepared/controller/export.json", "role": "controller", "fixture_tokenizer": True})[1]
        self.assertEqual((qa["status"], qa["records"]), ("validated", 50))
        self.assertFalse(qa["ready_for_training"])  # A fixture tokenizer never proves production compatibility.
        self.assertEqual(self.get("/controller/missing")[0], 404)
        self.assertEqual(self.post("/unknown")[0], 404)
        with self.assertRaisesRegex(ValueError, "INVALID_NUMERIC_BOUND"):
            self.post("/datasets/validate", {"path": "prepared/controller/export.json", "role": "controller", "sequence_length": 4096})

    def test_controller_cycle_requires_approval_and_explicit_execute(self):
        study = self.prepared(small=True); ident, pinned = study["study_id"], study["preparation_hash"]
        with self.assertRaisesRegex(ValueError, "CONTROLLER_APPROVAL_REQUIRED"):
            self.post("/controller/"+ident+"/start", {"preparation_hash": pinned, "execute": True})
        self.post("/controller/"+ident+"/approve", {"preparation_hash": pinned})
        with self.assertRaisesRegex(ValueError, "EXPLICIT_CONTROLLER_START_REQUIRED"):
            self.post("/controller/"+ident+"/start", {"preparation_hash": pinned, "execute": False})
        base = fingerprint(self.root/"models/fixture-student")
        self.post("/controller/"+ident+"/start", {"preparation_hash": pinned, "execute": True})
        status = self.wait(ident, {"TRAINED_PENDING_EVALUATION", "FAILED", "BUDGET_EXCEEDED"})
        self.assertEqual(status["state"], "TRAINED_PENDING_EVALUATION", status["error"])
        adapter = status["checkpoint"]["adapter_fingerprint"]
        with self.assertRaisesRegex(ValueError, "EVALUATED_CONTROLLER_REQUIRED"):
            self.post("/controller/"+ident+"/promote", {"adapter_fingerprint": adapter})
        self.post("/controller/"+ident+"/evaluate")
        status = self.wait(ident, {"COMPLETE", "FAILED", "BUDGET_EXCEEDED"})
        self.assertEqual(status["state"], "COMPLETE", status["error"])
        with self.assertRaisesRegex(ValueError, "STALE_CONTROLLER_PROMOTION"):
            self.post("/controller/"+ident+"/promote", {"adapter_fingerprint": "other"})
        promoted = self.post("/controller/"+ident+"/promote", {"adapter_fingerprint": adapter})[1]["promoted_model_id"]
        job = resolve_controller(self.lab.store, promoted, self.lab.model_root)
        self.assertEqual(job["teacher_adapter_fingerprint"], adapter)
        self.assertEqual(base, fingerprint(self.root/"models/fixture-student"))
        (Path(job["teacher_adapter"])/"adapter.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "CONTROLLER_CANDIDATE_CHANGED"): resolve_controller(self.lab.store, promoted, self.lab.model_root)

    def test_operator_tool_call_is_attributed_and_cannot_claim_the_model(self):
        result = self.post("/tools", {"actor": {"actor_type": "user_manual", "actor_id": "owner", "model_id": None}, "tool": "list_models", "arguments": {}})[1]
        self.assertEqual(result["status"], "completed"); self.assertFalse(result["weights_changed"])
        self.assertEqual(self.get("/sessions/"+result["session_id"])[1]["session_id"], result["session_id"])
        with self.assertRaisesRegex(ValueError, "LOCAL_CONTROLLER_ATTRIBUTION"):
            self.post("/tools", {"actor": {"actor_type": "local_controller", "actor_id": "x", "model_id": "fixture-controller"}, "tool": "list_models", "arguments": {}})

    def test_agent_session_callback_carries_controller_identity(self):
        self.lab.store.register(dict(self.lab.store.model("fixture-controller"), model_id="real-controller", backend="local_peft"))
        run = self.lab.create(read(self.root/"scaffold.json"))
        with patch("training_lab.agent_tools.ToolRouter._actor_available"), \
             patch.object(self.lab, "_worker", return_value={"action": {"type": "complete", "summary": "done"}}):
            session = self.post("/agent", {"run_id": run["run_id"], "controller_id": "real-controller"})[1]["session_id"]
            for _ in range(200):
                result = self.get("/sessions/"+session)[1]
                if result["status"] != "scheduled": break
                time.sleep(.01)
        self.assertEqual(result["status"], "completed", result)

    def test_controller_records_never_silently_truncate(self):
        self.prepared(); run = self.root/"smoke"
        job = {"config": {"mode": "fixture", "seed": 1, "hyperparameters": {"steps": 1, "rank": 4, "sequence_length": 512, "learning_rate": .001},
               "budget": {"max_tokens": 65536}, "model_id": "fixture-controller"}, "dataset": str(self.root/"data/prepared/controller/export.json"),
               "base": str(self.root/"models/fixture-student"), "base_fingerprint": fingerprint(self.root/"models/fixture-student"), "adapter": str(run/"adapter")}
        from training_lab.contracts import digest
        job["dataset_hash"] = digest(read(job["dataset"]))
        with self.assertRaisesRegex(ValueError, "SEQUENCE_TOO_LONG"): train(job, lambda *_: None, lambda: True)


if __name__ == "__main__": unittest.main()
