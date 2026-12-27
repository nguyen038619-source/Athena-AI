"""Promoted-student CPU fixture continuity, never a pretrained model benchmark."""
import copy
from pathlib import Path
import tempfile
import unittest
from training_lab.cli import fixture_init
from training_lab.contracts import config, digest, fingerprint, read
from training_lab.model_artifacts import inspect_model, resolve_student, validate_adapter
from training_lab.runtime import FixtureStudent, generator, train
from training_lab.storage import Store, atomic


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="athena-parent-fixture-")
        self.root = Path(self.temp.name).resolve(); fixture_init(self.root)
        self.base = self.root/"models/fixture-student"
        self.store = Store(self.root/"state")
        base_record = dict(read(self.root/"register.json"), role="student", kind="base", fingerprint=fingerprint(self.base))
        self.store.register(base_record)
        self.cfg = config(dict(read(self.root/"fixture-run.json"), hyperparameters={"steps": 2}))

    def tearDown(self): self.store.db.close(); self.temp.cleanup()

    def job(self, name, model_id="fixture-student", parent=None):
        cfg = copy.deepcopy(self.cfg); cfg["model_id"] = model_id
        job = {"config": cfg, "base": str(self.base), "base_fingerprint": fingerprint(self.base),
               "dataset": str(self.root/"data/owned.json"), "dataset_hash": digest(read(self.root/"data/owned.json")),
               "adapter": str(self.root/"state/runs"/name/"candidate/adapter")}
        if parent: job.update(starting_adapter=parent["starting_adapter"], starting_adapter_fingerprint=parent["starting_adapter_fingerprint"], lineage=parent["lineage"])
        return job

    def promote(self, name, model_id="fixture-student", parent=None):
        job = self.job(name, model_id, parent)
        manifest = train(job, lambda *_: None, lambda: True)
        record = {"model_id": name, "kind": "candidate", "role": "student", "base_id": model_id,
                  "adapter": job["adapter"], "checkpoint": manifest, "promoted_at": "2026-12-26T00:00:00Z"}
        self.store.register(record)
        return record

    def test_inspection_is_local_and_does_not_guess_counts(self):
        metadata = inspect_model(self.base, expected_fingerprint=fingerprint(self.base))
        self.assertEqual(metadata["architecture"]["kind"], "character-low-rank-fixture-v1")
        self.assertIsNone(metadata["total_parameters"])
        self.assertEqual(metadata["causal_diagnosis"], "not_inferred")
        with self.assertRaisesRegex(ValueError, "BASE_CHANGED"): inspect_model(self.base, expected_fingerprint="wrong")

    def test_resolve_base_and_reject_controller_role(self):
        base = resolve_student(self.store, "fixture-student", self.root/"models")
        self.assertIsNone(base["hyperparameters"]); self.assertIsNone(base["starting_adapter"])
        self.store.register(dict(self.store.model("fixture-student"), model_id="controller", role="teacher"))
        with self.assertRaisesRegex(ValueError, "STUDENT_MODEL_REQUIRED"): resolve_student(self.store, "controller", self.root/"models")

    def test_continuation_changes_new_adapter_preserves_base_and_parent(self):
        first = self.promote("version-one")
        parent = resolve_student(self.store, "version-one", self.root/"models")
        original = fingerprint(self.base); original_parent = fingerprint(first["adapter"])
        job = self.job("version-two", "version-one", parent)
        loaded = FixtureStudent(self.base, 4, adapter=first["adapter"])
        self.assertEqual(generator(job)("hello", 3), loaded.generate("hello", 3))
        second = self.promote("version-two", "version-one", parent)
        self.assertNotEqual(original_parent, fingerprint(second["adapter"]))
        self.assertEqual(original_parent, fingerprint(first["adapter"]))
        self.assertEqual(original, fingerprint(self.base))
        latest = resolve_student(self.store, "version-two", self.root/"models")
        self.assertEqual(latest["lineage"], ["fixture-student", "version-one", "version-two"])
        self.assertEqual(latest["hyperparameters"], self.cfg["hyperparameters"])
        self.assertEqual(latest["base_record"]["model_id"], "fixture-student")
        self.assertEqual(latest["model_record"]["model_id"], "version-two")
        self.assertIsInstance(FixtureStudent(self.base, 4, adapter=second["adapter"]).generate("x", 2), str)

    def test_unapproved_or_cyclic_registry_rejected(self):
        self.store.register({"model_id": "unapproved", "kind": "candidate", "role": "student", "base_id": "fixture-student"})
        with self.assertRaisesRegex(ValueError, "PROMOTION_REQUIRED"): resolve_student(self.store, "unapproved", self.root/"models")
        self.store.register({"model_id": "cycle", "kind": "candidate", "role": "student", "base_id": "cycle", "promoted_at": "yes"})
        with self.assertRaisesRegex(ValueError, "CYCLIC"): resolve_student(self.store, "cycle", self.root/"models")

    def test_state_path_escape_and_symlink_rejected(self):
        first = self.promote("version-one")
        outside = dict(first, model_id="outside", adapter=str(self.base))
        self.store.register(outside)
        with self.assertRaisesRegex(ValueError, "PATH_OUTSIDE_ROOT"): resolve_student(self.store, "outside", self.root/"models")
        link = self.root/"state/link"; link.symlink_to(Path(first["adapter"]), target_is_directory=True)
        self.store.register(dict(first, model_id="linked", adapter=str(link)))
        with self.assertRaisesRegex(ValueError, "SYMLINK_REFUSED"): resolve_student(self.store, "linked", self.root/"models")

    def test_changed_or_missing_adapter_rejected(self):
        first = self.promote("version-one")
        atomic(Path(first["adapter"])/"adapter.json", {"tampered": True})
        with self.assertRaisesRegex(ValueError, "CANDIDATE_CHANGED"): resolve_student(self.store, "version-one", self.root/"models")
        Path(first["adapter"]).rename(Path(first["adapter"]).with_name("moved"))
        with self.assertRaisesRegex(ValueError, "ADAPTER_DIRECTORY_REQUIRED"): resolve_student(self.store, "version-one", self.root/"models")

    def test_continuation_rejects_rank_change_and_overwrite(self):
        first = self.promote("version-one"); parent = resolve_student(self.store, "version-one", self.root/"models")
        job = self.job("version-two", "version-one", parent); job["config"]["hyperparameters"]["rank"] = 2
        with self.assertRaisesRegex(ValueError, "ADAPTER_RANK_MISMATCH"): train(job, lambda *_: None, lambda: True)
        job = self.job("version-two", "version-one", parent); job["adapter"] = first["adapter"]
        with self.assertRaisesRegex(ValueError, "OVERWRITES_PARENT"): train(job, lambda *_: None, lambda: True)
        job = self.job("version-two", "version-one", parent); job["adapter"] = str(self.base/"adapter")
        with self.assertRaisesRegex(ValueError, "OVERWRITES_BASE"): train(job, lambda *_: None, lambda: True)

    def test_parent_fingerprint_required_and_verified_at_runtime(self):
        first = self.promote("version-one"); parent = resolve_student(self.store, "version-one", self.root/"models")
        job = self.job("version-two", "version-one", parent)
        job.pop("starting_adapter_fingerprint")
        with self.assertRaisesRegex(ValueError, "FINGERPRINT_REQUIRED"): generator(job)
        job["starting_adapter_fingerprint"] = "wrong"
        with self.assertRaisesRegex(ValueError, "STARTING_ADAPTER_CHANGED"): generator(job)

    def test_peft_compatibility_validation_without_ml_imports(self):
        adapter = self.root/"state/peft-fixture"; adapter.mkdir()
        cfg = {"peft_type": "LORA", "task_type": "CAUSAL_LM", "r": 4, "target_modules": ["q_proj", "v_proj"]}
        atomic(adapter/"adapter_config.json", cfg)
        (adapter/"adapter_model.safetensors").write_bytes(b"protocol fixture; never loaded as tensors")
        self.assertEqual(validate_adapter(adapter, self.cfg["hyperparameters"], "local_peft")["rank"], 4)
        atomic(adapter/"adapter_config.json", dict(cfg, target_modules=["k_proj"]))
        with self.assertRaisesRegex(ValueError, "TARGET_MISMATCH"): validate_adapter(adapter, self.cfg["hyperparameters"], "local_peft")


if __name__ == "__main__": unittest.main()
