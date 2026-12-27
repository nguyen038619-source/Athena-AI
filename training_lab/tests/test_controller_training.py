"""Controller preparation and owned tiny role fixtures; no production fine tunes."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from training_lab.cli import fixture_init
from training_lab.contracts import canonical, digest, fingerprint, read
from training_lab.controller_evaluation import compare_controller, model_prompt, score_predictions, validate_suite
from training_lab.controller_training import ControllerTrainingService, classify_runtime_error, controller_config
from training_lab.runtime import runtime_error_code, training_controls
from training_lab.storage import Store, atomic


def answer(decision="approve", rationale="A bounded reviewed fixture."):
    return {"decision": decision, "action": "bounded_lora", "evidence_ids": ["diagnostic"],
            "budget": {"max_steps": 2, "max_tokens": 1000, "max_seconds": 30, "max_memory_bytes": 104857600},
            "hyperparameters": {"rank": 4, "target_modules": ["q_proj", "v_proj"], "sequence_length": 128},
            "rationale": rationale, "expected_outcome": {"status": "unknown", "hypothetical": True}}


def suite():
    return {"schema_version": "1.0.0", "role": "controller", "split": "protected_diagnostic", "tasks": [
        {"id": "heldout-one", "family": "heldout-family", "prompt": "Use the diagnostic to choose a bounded plan.",
         "evidence_ids": ["diagnostic"], "allowed_actions": ["bounded_lora"], "budget": answer()["budget"],
         "required_evidence_ids": ["diagnostic"], "expected_decision": "approve", "fixture": True}]}


class ControllerPreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="athena-controller-fixture-"); self.root = Path(self.temp.name).resolve()
        fixture_init(self.root); self.store = Store(self.root/"registry")
        registration = dict(read(self.root/"register.json"), model_id="owned-controller", role="teacher", kind="base",
                            fingerprint=fingerprint(self.root/"models/fixture-student"))
        self.store.register(registration)
        self.service = ControllerTrainingService(self.store, self.root/"models", self.root/"data", self.root/"controller-studies", evaluation_root=self.root/"evaluation")
        records = []
        for index, split in enumerate(("train", "validation")):
            records.append({"id": "record-"+str(index), "family": "sft-family-"+str(index), "split": split,
                            "prompt": "Choose the reviewed bounded plan.", "answer": canonical(answer(rationale="Reviewed scenario "+str(index))),
                            "license": "owned", "source_revision": "owned-hypothetical-v1", "verified": True,
                            "training_eligible": True, "skill_ids": ["bounded_planning"]})
        self.data = {"schema_version": "1.0.0", "role": "controller", "records": records}
        atomic(self.root/"data/controller.json", self.data); atomic(self.root/"evaluation/controller.json", suite())
        self.body = {"controller_id": "owned-controller", "dataset": "controller.json", "diagnostics": "controller.json",
                     "config": {"mode": "fixture", "hyperparameters": {"steps": 2, "sequence_length": 512}, "budget": {"max_seconds": 30}}}

    def tearDown(self): self.store.db.close(); self.temp.cleanup()

    def prepared(self): return self.service.prepare(self.body)
    def approved(self):
        prepared = self.prepared(); self.service.approve(prepared["study_id"], {"preparation_hash": prepared["preparation_hash"]})
        return prepared

    def test_prepare_does_not_import_torch_or_change_weights(self):
        original = fingerprint(self.root/"models/fixture-student")
        with patch("training_lab.runtime.peft_model", side_effect=AssertionError("must not load model")):
            prepared = self.prepared()
        self.assertEqual(prepared["state"], "PREPARED"); self.assertTrue(prepared["preflight"]["no_training_performed"])
        self.assertEqual(original, fingerprint(self.root/"models/fixture-student"))
        self.assertFalse((self.root/"controller-studies"/prepared["study_id"] /"candidate").exists())

    def test_wrong_role_refused(self):
        self.store.register(dict(self.store.model("owned-controller"), model_id="student", role="student"))
        with self.assertRaisesRegex(ValueError, "CONTROLLER_MODEL_REQUIRED"): self.service.prepare(dict(self.body, controller_id="student"))

    def test_dataset_role_and_protected_split_refused(self):
        for data in (dict(self.data, role="student"), dict(self.data, records=[dict(self.data["records"][0], split="protected_diagnostic"), self.data["records"][1]])):
            atomic(self.root/"data/controller.json", data)
            with self.assertRaises(ValueError): self.prepared()

    def test_diagnostic_family_leakage_refused(self):
        protected = suite(); protected["tasks"][0]["family"] = self.data["records"][0]["family"]
        atomic(self.root/"evaluation/controller.json", protected)
        with self.assertRaisesRegex(ValueError, "DIAGNOSTIC_LEAKAGE"): self.prepared()

    def test_exact_approval_and_explicit_start_required(self):
        prepared = self.prepared(); sid = prepared["study_id"]
        with self.assertRaisesRegex(ValueError, "EXPLICIT_CONTROLLER_START"): self.service.start(sid, {"preparation_hash": prepared["preparation_hash"]})
        with self.assertRaisesRegex(ValueError, "APPROVAL_REQUIRED"): self.service.start(sid, {"preparation_hash": prepared["preparation_hash"]}, execute=True)
        with self.assertRaisesRegex(ValueError, "STALE_CONTROLLER_APPROVAL"): self.service.approve(sid, {"preparation_hash": "stale"})

    def test_mutated_base_or_data_block_approved_start(self):
        prepared = self.approved(); sid = prepared["study_id"]
        atomic(self.root/"data/controller.json", dict(self.data, role="student"))
        with self.assertRaisesRegex(ValueError, "INPUT_CHANGED"): self.service.start(sid, {"preparation_hash": prepared["preparation_hash"]}, execute=True)

    def test_tiny_owned_controller_update_and_clean_reload(self):
        prepared = self.approved(); original = fingerprint(self.root/"models/fixture-student")
        result = self.service.start(prepared["study_id"], {"preparation_hash": prepared["preparation_hash"]}, execute=True)
        self.assertEqual(result["state"], "TRAINED_PENDING_EVALUATION", result.get("error"))
        self.assertEqual(result["checkpoint"]["role"], "controller"); self.assertTrue(result["checkpoint"]["parameters_changed"])
        self.assertTrue(result["checkpoint"]["reload_verified"]); self.assertEqual(original, fingerprint(self.root/"models/fixture-student"))
        self.assertTrue(result["fixture"]); self.assertIsNone(result["evaluation"])

    def test_generated_heldout_evaluation_has_real_denominators(self):
        prepared = self.approved(); sid = prepared["study_id"]
        self.service.start(sid, {"preparation_hash": prepared["preparation_hash"]}, execute=True)
        result = self.service.evaluate(sid)
        self.assertEqual(result["state"], "COMPLETE")
        self.assertEqual(result["evaluation"]["baseline"]["source"], "local_model_generation")
        self.assertEqual(result["evaluation"]["candidate"]["metrics"]["attempted"], 1)
        self.assertTrue(result["evaluation"]["fixture"]); self.assertFalse(result["evaluation"]["automatic_promotion"])

    def test_oom_is_classified_and_preserves_last_good(self):
        prepared = self.approved(); sid = prepared["study_id"]
        atomic(self.root/"controller-studies"/sid/"candidate/last_good.json", {"step": 1, "complete_training": False})
        with patch.object(self.service, "_worker", side_effect=RuntimeError("CUDA out of memory")):
            result = self.service.start(sid, {"preparation_hash": prepared["preparation_hash"]}, execute=True)
        self.assertEqual(result["error"], "CONTROLLER_OUT_OF_MEMORY"); self.assertEqual(result["last_good"]["step"], 1)
        self.assertEqual(runtime_error_code(MemoryError()), "HOST_OUT_OF_MEMORY")

    def test_cancel_and_no_protected_diagnostic_copy(self):
        prepared = self.approved(); sid = prepared["study_id"]
        self.service.cancel(sid)
        with self.assertRaisesRegex(ValueError, "APPROVAL_REQUIRED"): self.service.start(sid, {"preparation_hash": prepared["preparation_hash"]}, execute=True)
        copied = read(self.root/"controller-studies"/sid/"data/controller-export.json")
        self.assertNotIn("heldout-one", canonical(copied)); self.assertNotIn("expected_decision", canonical(copied))

    def test_microbatch_controls_and_token_ceiling(self):
        body = copy.deepcopy(self.body); body["config"]["hyperparameters"].update(micro_batch_size=2, gradient_accumulation_steps=2, eval_every=2, save_every=2)
        prepared = self.service.prepare(body); sid = prepared["study_id"]
        self.service.approve(sid, {"preparation_hash": prepared["preparation_hash"]})
        result = self.service.start(sid, {"preparation_hash": prepared["preparation_hash"]}, execute=True)
        self.assertEqual(result["state"], "TRAINED_PENDING_EVALUATION", result.get("error"))
        self.assertEqual(result["checkpoint"]["training_controls"]["gradient_accumulation_steps"], 2)
        events = [json.loads(line) for line in (self.root/"controller-studies"/sid/"training/events.jsonl").read_text().splitlines()]
        metrics = [e["payload"] for e in events if e["type"] == "optimizer_step"]
        self.assertIsNone(metrics[0]["validation_loss"]); self.assertIsNotNone(metrics[-1]["validation_loss"])
        count = len(self.data["records"][0]["answer"])*2*2*2
        self.assertEqual(result["checkpoint"]["tokens"], count)
        replay = self.service.events(sid)
        self.assertEqual([e["sequence"] for e in replay["events"]], list(range(1, len(replay["events"])+1)))
        self.assertEqual(self.service.events(sid, replay["cursor"])["events"], [])
        with self.assertRaises(ValueError): training_controls({"steps": 2, "micro_batch_size": True})

    def test_token_ceiling_blocks_before_optimizer_update(self):
        body = copy.deepcopy(self.body); body["config"]["budget"]["max_tokens"] = 1
        prepared = self.service.prepare(body); sid = prepared["study_id"]
        self.service.approve(sid, {"preparation_hash": prepared["preparation_hash"]})
        result = self.service.start(sid, {"preparation_hash": prepared["preparation_hash"]}, execute=True)
        self.assertEqual(result["state"], "BUDGET_EXCEEDED")
        self.assertEqual(result["error"], "TOKEN_BUDGET_EXCEEDED")
        self.assertFalse(any(e["type"] == "optimizer_step" for e in self.service.events(sid)["events"]))

    def test_candidate_tamper_blocks_diagnostic_generation(self):
        prepared = self.approved(); sid = prepared["study_id"]
        self.service.start(sid, {"preparation_hash": prepared["preparation_hash"]}, execute=True)
        atomic(self.root/"controller-studies"/sid/"candidate/adapter/adapter.json", {"tampered": True})
        with self.assertRaisesRegex(ValueError, "CANDIDATE_CHANGED"): self.service.evaluate(sid)


class ControllerDiagnosticTests(unittest.TestCase):
    def test_predictions_score_evidence_budget_and_missing_outputs(self):
        good = score_predictions(suite(), {"heldout-one": answer()}, model_id="controller", checkpoint_id="base")
        self.assertEqual(good["metrics"]["passing"], 1)
        bad = answer(); bad["evidence_ids"] = ["invented"]
        report = score_predictions(suite(), {"heldout-one": bad}, model_id="controller", checkpoint_id="candidate")
        self.assertEqual(report["metrics"]["valid"], 0)
        missing = score_predictions(suite(), {}, model_id="controller", checkpoint_id="candidate")
        self.assertEqual(missing["metrics"]["attempted"], 1); self.assertEqual(missing["metrics"]["passing"], 0)
        self.assertEqual(compare_controller(good, missing)["delta"], -1)
        malformed = copy.deepcopy(missing); malformed["metrics"]["success_fraction"] = float("nan")
        with self.assertRaisesRegex(ValueError, "DENOMINATOR_MISMATCH"): compare_controller(good, malformed)

    def test_expected_decision_is_excluded_from_model_prompt(self):
        prompt = model_prompt(suite()["tasks"][0])
        self.assertNotIn("expected_decision", prompt); self.assertNotIn("required_evidence_ids", prompt)
        self.assertIn("available_evidence_ids", prompt)

    def test_wrong_suite_and_infeasible_prediction(self):
        with self.assertRaisesRegex(ValueError, "SUITE_REQUIRED"): validate_suite(dict(suite(), role="student"))
        bad = answer(); bad["budget"]["max_steps"] = 999
        self.assertEqual(score_predictions(suite(), {"heldout-one": bad}, model_id="controller", checkpoint_id="candidate")["metrics"]["passing"], 0)


if __name__ == "__main__": unittest.main()
