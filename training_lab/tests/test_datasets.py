"""Owned data QA. Judge acceptances used here are explicit protocol fixtures, not execution claims."""
import copy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from training_lab import datasets as factory
from training_lab.contracts import digest, read
from codejudge import AnalysisRequest, SourceUnit, analyze
from codejudge.contracts import RunResult, TestResult
from codejudge.isolation import REQUIRED_GUARANTEES


class CharacterTokenizer:
    is_test_fixture = True
    name_or_path = "owned-test-character-tokenizer"
    chat_template = None
    def __call__(self, text, add_special_tokens=True):
        return {"input_ids":([1] if add_special_tokens else [])+[ord(c)+2 for c in text]}


class DatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = tempfile.TemporaryDirectory(); cls.root = Path(cls.fixture.name).resolve()
        cls.manifest = factory.prepare_demo(cls.root/"data",cls.root/"protected")
        cls.controller = read(cls.root/"data/controller/source.json")
        cls.student = read(cls.root/"data/student/source.json")
        cls.protected_controller = read(cls.root/"protected/controller_records.json")

    @classmethod
    def tearDownClass(cls): cls.fixture.cleanup()

    def test_exact_demo_counts_and_role_separation(self):
        self.assertEqual(self.manifest["controller"]["records"],74)
        self.assertEqual(self.manifest["controller"]["splits"],{"train":60,"development":14})
        self.assertEqual(self.manifest["controller"]["protected_count"],10)
        self.assertEqual(self.manifest["student"]["records"],78)
        self.assertEqual(self.manifest["student"]["eligible_records"],0)
        self.assertEqual(self.manifest["student"]["protected_count"],3)
        self.assertIsNone(self.manifest["student"]["export"])
        self.assertEqual(len(self.manifest["controller"]["per_skill"]),11)

    def test_student_examples_are_right_and_stay_apart_from_the_tests(self):
        import contextlib, io, sys
        from unittest.mock import patch
        from training_lab.dataset_fixtures import development_tasks, student_cases
        cases = student_cases(); used = [c for c in cases if c["answer"]]
        self.assertEqual([sum(c["split"] == s for c in cases) for s in ("train", "development", "protected")], [64, 12, 3])
        measured = {s for t in development_tasks() for s in t["skill_ids"]}
        for case in used:
            self.assertLessEqual(set(case["skill_ids"]), measured)
            for test in case["tests"]:  # Project-written programs only; model output is never run this way.
                out = io.StringIO()
                with patch.object(sys, "stdin", io.StringIO(test["input"])), contextlib.redirect_stdout(out): exec(compile(case["answer"], case["id"], "exec"), {"__name__": "__main__"})
                self.assertEqual(out.getvalue(), test["expected"], case["id"])
        closest = max((len(a & b)/len(a | b), case["id"], other["id"]) for case in used for other in development_tasks()+[c for c in cases if c["split"] == "protected"]
                      for a, b in [(factory._shingles(case["prompt"]), factory._shingles(other["prompt"]))])
        self.assertLess(closest[0], .5, closest)

    def test_controller_export_is_runtime_format_without_protected_content(self):
        path=self.root/"data/controller/export.json"; exported=read(path)
        self.assertEqual(exported["role"],"controller"); self.assertEqual(len(exported["records"]),74)
        self.assertEqual({r["split"] for r in exported["records"]},{"train","validation"})
        families={r["family"] for r in exported["records"]}
        for record in self.protected_controller["records"]:
            self.assertNotIn(record["family"],families)
            self.assertNotIn(record["id"],path.read_text())
        self.assertEqual(factory.validate_export(path,role="controller")["status"],"validated")

    def test_missing_tokenizer_is_not_a_compatibility_claim(self):
        qa=factory.validate_dataset(self.controller,role="controller")
        self.assertTrue(qa["ready_for_export"]); self.assertFalse(qa["ready_for_training"])
        self.assertEqual(qa["tokenization"]["status"],"unavailable")

    def test_character_mask_qa_is_explicitly_synthetic(self):
        qa=factory.validate_dataset(self.controller,tokenizer=CharacterTokenizer(),sequence_length=8192)
        self.assertEqual(qa["tokenization"]["status"],"passed")
        self.assertEqual(qa["tokenization"]["checked_records"],74)
        self.assertTrue(all(r["answer_mask_checked"] for r in qa["tokenization"]["records"]))
        self.assertEqual(qa["tokenization"]["tokenizer_kind"],"synthetic_fixture")
        self.assertFalse(qa["ready_for_training"])

    def test_truncation_and_empty_answer_tokens_block_readiness(self):
        qa=factory.validate_dataset(self.controller,tokenizer=CharacterTokenizer(),sequence_length=16)
        self.assertFalse(qa["ready_for_export"]); self.assertEqual(qa["tokenization"]["status"],"failed")
        self.assertTrue(all(e["code"]=="TOKEN_TRUNCATION" for e in qa["tokenization"]["errors"]))
        class EmptyAnswer(CharacterTokenizer):
            def __call__(self,text,add_special_tokens=True): return {"input_ids":[1] if add_special_tokens else []}
        self.assertEqual(factory.tokenizer_qa(self.controller["records"][:1],EmptyAnswer(),8192)["errors"][0]["code"],"INVALID_TOKENIZER_OUTPUT")

    def test_role_and_unknown_schema_fields_refused(self):
        with self.assertRaisesRegex(ValueError,"ROLE"): factory.validate_dataset(self.controller,role="student")
        data=copy.deepcopy(self.controller);data["records"][0]["role"]="student"
        with self.assertRaises(ValueError): factory.validate_dataset(data)
        data=copy.deepcopy(self.controller);data["shell_command"]="no"
        with self.assertRaises(ValueError): factory.validate_dataset(data)

    def test_license_and_provenance_required(self):
        for key,value in (("license","unknown"),("revision",""),("third_party_output",True)):
            data=copy.deepcopy(self.controller);data["records"][0]["source"][key]=value
            with self.assertRaises(ValueError): factory.validate_dataset(data)

    def test_secrets_refused_before_export(self):
        data=copy.deepcopy(self.controller);data["records"][0]["source"]["attribution"]="sk-"+"x"*24
        with self.assertRaisesRegex(ValueError,"SECRET"): factory.validate_dataset(data)

    def test_nonfinite_diagnostics_refused(self):
        data=copy.deepcopy(self.controller);data["records"][0]["task"]["scenario"]["facts"]["samples"]=float("nan")
        with self.assertRaises(ValueError): factory.validate_dataset(data)

    def test_family_contamination_refused(self):
        data=copy.deepcopy(self.controller);train=data["records"][0];dev=next(r for r in data["records"] if r["split"]=="development")
        dev["family"]=train["family"]
        with self.assertRaisesRegex(ValueError,"FAMILY_SPLIT"): factory.validate_dataset(data)

    def test_transformed_student_solution_cannot_cross_splits(self):
        data=copy.deepcopy(self.student);train=data["records"][0];dev=next(r for r in data["records"] if r["split"]=="development")
        dev["answer"]=train["answer"].replace("a,b","x,y").replace("a+b","x+y")
        dev["deduplication"]=factory._fingerprints(dev["prompt"],dev["answer"])
        with self.assertRaisesRegex(ValueError,"TRANSFORMED_SOLUTION"): factory.validate_dataset(data)

    def test_near_duplicate_prompt_cannot_cross_splits(self):
        data=copy.deepcopy(self.controller);source=data["records"][0]
        clone=copy.deepcopy(source);clone["id"]="near-clone";clone["family"]="near-clone-family";clone["split"]="development"
        clone["source"]["origin_id"]="near-clone-origin"
        clone["training_eligible"]=False;clone["prompt"]+=" Additional wording."
        clone["deduplication"]=factory._fingerprints(clone["prompt"],clone["answer"]);data["records"].append(clone)
        with self.assertRaisesRegex(ValueError,"NEAR_DUPLICATE"): factory.validate_dataset(data)

    def test_protected_rows_cannot_enter_source_or_export(self):
        data=copy.deepcopy(self.controller);data["records"].append(self.protected_controller["records"][0])
        with self.assertRaisesRegex(ValueError,"PROTECTED_CONTENT"): factory.validate_dataset(data)

    def test_controller_targets_independently_checked(self):
        record=self.controller["records"][0];scenario=record["task"]["scenario"];target=json.loads(record["answer"])
        for change in ({"decision":"reject"},{"action":"arbitrary_shell"},{"evidence_ids":["invented"]},
                       {"budget":dict(target["budget"],max_steps=9999)},{"expected_outcome":{"status":"measured_improvement","hypothetical":False}}):
            with self.assertRaises(ValueError): factory.validate_controller_target(scenario,dict(target,**change))

    def test_unverified_student_targets_stay_diagnostic_only(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError,"NOT_READY"): factory.export_dataset(self.student,Path(folder)/"student.json",role="student")
        self.assertTrue(all(not r["training_eligible"] for r in self.student["records"] if r["split"]=="diagnostic"))
        poisoned=copy.deepcopy(self.student);poisoned["records"][0]["training_eligible"]=True
        with self.assertRaisesRegex(ValueError,"CODEJUDGE_ACCEPTANCE"): factory.validate_dataset(poisoned)

    def test_student_positive_export_requires_matching_report_and_isolation(self):
        # These are contract fixtures, not independently executed reference programs.
        data=copy.deepcopy(self.student);selected=[data["records"][0],next(r for r in data["records"] if r["split"]=="development")]
        for row in selected:
            source=SourceUnit("protocol-fixture.py","python",factory._sha(row["answer"]),"utf-8",row["answer"])
            report=replace(analyze(AnalysisRequest(source)),status="completed",test_results=(TestResult("fixture-only",RunResult("accepted"),"tokens"),)).to_dict()
            row["verification"]={"method":"codejudge","status":"accepted","report":report,
                                 "isolation":{"available":True,"runner":"protocol-fixture-only","guarantees":sorted(REQUIRED_GUARANTEES)}}
            row["training_eligible"]=True
        data["records"]=selected
        with tempfile.TemporaryDirectory() as folder:
            result=factory.export_dataset(data,Path(folder).resolve()/"export.json",role="student")
            self.assertEqual(result["records"],2)
            self.assertEqual(factory.validate_export(result["path"],role="student")["status"],"validated")
        selected[0]["verification"]["isolation"]["available"]=False
        with self.assertRaisesRegex(ValueError,"ISOLATION"): factory.validate_dataset(data)

    def test_export_hash_and_count_tampering_detected(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder).resolve()/"export.json";factory.export_dataset(self.controller,path,role="controller")
            exported=read(path);exported["records"][0]["answer"]+=" "
            path.write_text(json.dumps(exported))
            with self.assertRaisesRegex(ValueError,"EXPORT_HASH"): factory.validate_export(path,role="controller")

    def test_prepare_idempotent_and_protected_root_must_be_separate(self):
        same=factory.prepare_demo(self.root/"data",self.root/"protected")
        self.assertEqual(same["controller"]["hash"],self.manifest["controller"]["hash"])
        with self.assertRaisesRegex(ValueError,"PROTECTED_ROOT"): factory.prepare_demo(self.root/"data",self.root/"data/protected")


if __name__ == "__main__": unittest.main()
