"""No production models: readiness, role boundaries and sealed-evaluation policy."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from training_lab.cli import fixture_init
from training_lab.contracts import read
from training_lab.storage import atomic
from training_lab.supervisor import Supervisor
from training_lab.preflight import memory_snapshot, readiness
from training_lab.evaluation import ProtectedEvaluation


class Gates(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name).resolve(); fixture_init(self.root)
        self.lab = Supervisor(self.root/"state", self.root/"models", self.root/"data", self.root/"evaluation")
        self.lab.register(read(self.root/"register.json"))

    def tearDown(self): self.lab.close(); self.lab.store.db.close(); self.temp.cleanup()

    def test_readiness_reports_missing_real_models_and_never_starts_training(self):
        with patch("training_lab.preflight.hardware_graph", return_value={"status": "unavailable"}):
            report = readiness(self.lab)
        self.assertFalse(report["production_training_ready"])
        self.assertFalse(report["production_training_started"])
        self.assertEqual(report["phase"], "PRETRAINING_READINESS")
        self.assertIn("controller_model", [c["id"] for c in report["checks"] if c["status"] == "blocked"])
        self.assertEqual(self.lab.store.list(), [])

    def test_host_memory_has_units_and_unknown_is_not_zero(self):
        sample = memory_snapshot(); self.assertEqual(sample["unit"], "bytes")
        self.assertTrue(sample["total_bytes"] is None or sample["total_bytes"] > 0)
        self.assertTrue(sample["available_bytes"] is None or sample["available_bytes"] >= 0)

    def test_disk_accounting_survives_files_renamed_mid_scan(self):
        from training_lab.limits import directory_bytes
        folder = self.root/"scan"; folder.mkdir(); (folder/"kept").write_bytes(b"1234"); (folder/"gone.tmp").write_bytes(b"12")
        original = Path.is_file
        def racing(path, **kwargs):
            found = original(path, **kwargs)
            if path.name == "gone.tmp" and found: path.unlink()
            return found
        with patch.object(Path, "is_file", racing): self.assertEqual(directory_bytes(folder), 4)

    def test_controller_dataset_cannot_enter_student_path(self):
        data = read(self.root/"data/owned.json"); data["role"] = "controller"; atomic(self.root/"data/owned.json", data)
        with self.assertRaisesRegex(ValueError, "STUDENT_DATASET_REQUIRED"): self.lab.create(read(self.root/"scaffold.json"))

    def test_sealed_protocol_is_pinned_one_shot_and_not_feedback(self):
        service = ProtectedEvaluation(self.root/"state", self.root/"evaluation")
        protocol = service.register({"protocol_id": "final-v1", "path": "owned.json", "split": "protected_test"})
        self.assertNotIn("path", protocol)
        args = dict(model_id="fixture-student", checkpoint_id="checkpoint", protocol_id="final-v1", expected_hash=protocol["hash"])
        with self.assertRaisesRegex(ValueError, "STALE_PROTECTED_APPROVAL"): service.claim(**dict(args, expected_hash="bad"))
        claim = service.claim(**args)
        with self.assertRaisesRegex(ValueError, "ALREADY_CLAIMED"): service.claim(**args)
        result = {"tasks": [{"task_id": "length_test", "valid": True, "passed": False, "code": "pass"}],
                  "metrics": {"evaluated": 1, "valid": 1, "passing": 0, "pass_at_1": 0.0, "fixture": True}}
        receipt = service.complete(claim, result)
        self.assertFalse(receipt["feedback_allowed"])
        self.assertNotIn("code", str(receipt["outcomes"]))
        with self.assertRaisesRegex(ValueError, "ALREADY_FINAL"): service.complete(claim, result)

    def test_sealed_protocol_changes_and_bad_splits_refused(self):
        service = ProtectedEvaluation(self.root/"state", self.root/"evaluation")
        with self.assertRaisesRegex(ValueError, "PROTECTED_SPLIT_REQUIRED"):
            service.register({"protocol_id": "final", "path": "owned.json", "split": "development"})
        service.register({"protocol_id": "final", "path": "owned.json", "split": "protected_test"})
        data = read(self.root/"evaluation/owned.json"); data["tasks"][0]["prompt"] = "changed"; atomic(self.root/"evaluation/owned.json", data)
        with self.assertRaisesRegex(ValueError, "PROTECTED_PROTOCOL_CHANGED"): service.protocol("final")

    def test_approved_research_source_can_remain_training_ineligible(self):
        from training_lab.research import Requirement, ResearchBudget, OwnedSourceProvider
        bundle = read(self.root/"data/owned-research.json"); bundle["sources"][0]["training_eligible"] = False
        rows = OwnedSourceProvider(bundle["sources"]).acquire(Requirement.from_dict(bundle["requirement"]), ResearchBudget.from_dict(bundle["budget"]))
        self.assertFalse(rows[0]["training_eligible"])


if __name__ == "__main__": unittest.main()
