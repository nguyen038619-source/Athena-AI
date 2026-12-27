"""Target-PC session and real-model text handling, on fixtures and stand-ins."""
import importlib.util
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
from training_lab import pc_training
from training_lab.cli import fixture_init
from training_lab.contracts import digest, fingerprint, read
from training_lab.formatting import CODE_INSTRUCTION, answer_ids, prompt_ids, unfence
from training_lab.storage import atomic
from training_lab.supervisor import Supervisor
from training_lab.teacher import merge_choices

HAS_ML = all(importlib.util.find_spec(n) for n in ("torch", "transformers", "peft", "accelerate", "tokenizers"))


class ChatTokenizer:
    chat_template = "yes"; eos_token_id = 7
    def apply_chat_template(self, messages, tokenize, add_generation_prompt): return "<user>"+messages[0]["content"]+"<assistant>"
    def __call__(self, text, add_special_tokens=True): return {"input_ids": [ord(c) for c in text]}


class Formatting(unittest.TestCase):
    def test_prompt_uses_chat_format_and_answer_ends(self):
        text = "".join(map(chr, prompt_ids(ChatTokenizer(), "Add.")))
        self.assertEqual(text, "<user>Add.\n"+CODE_INSTRUCTION+"<assistant>")
        self.assertNotIn(CODE_INSTRUCTION, "".join(map(chr, prompt_ids(ChatTokenizer(), "Plan.", "controller"))))
        self.assertEqual(answer_ids(ChatTokenizer(), "x"), [ord("x"), 7])
        self.assertEqual(answer_ids(ChatTokenizer(), ""), [])

    def test_unfence_only_removes_the_wrapper(self):
        self.assertEqual(unfence("Sure:\n```python\nprint(1)\n```\nDone"), "print(1)\n")
        self.assertEqual(unfence("```\nprint(1)"), "print(1)")
        self.assertEqual(unfence("print(1)\n"), "print(1)\n")


class ControllerChoices(unittest.TestCase):
    template = {"skill_ids": ["a", "b"], "evidence_ids": ["e"], "rationale": "", "base_fingerprint": "pinned", "budget": {"max_steps": 24},
                "hyperparameters": {"steps": 24, "learning_rate": .0002, "rank": 8, "save_every": 6, "eval_every": 6, "device": "cuda"}}
    choices = {"skill_ids": ["a"], "evidence_ids": ["e"], "steps": 12, "learning_rate": .0001, "rank": 4, "rationale": "Short run."}

    def test_choices_fill_the_plan_but_cannot_touch_identity(self):
        plan = merge_choices(self.template, self.choices)
        self.assertEqual((plan["hyperparameters"]["steps"], plan["hyperparameters"]["device"], plan["base_fingerprint"]), (12, "cuda", "pinned"))
        for bad in (dict(self.choices, base_fingerprint="x"), dict(self.choices, steps=25), dict(self.choices, steps=3), {"steps": 12}):
            with self.assertRaises(ValueError): merge_choices(self.template, bad)


@unittest.skipIf(os.name == "nt", "uses a POSIX stand-in for the docker command")
class SlowContainerStart(unittest.TestCase):
    def test_startup_is_not_charged_to_the_program_but_loops_still_time_out(self):
        from codejudge.contracts import SourceUnit
        from codejudge.judging import Limits
        from training_lab.isolation import DockerRunner
        with tempfile.TemporaryDirectory() as temp:
            fake = Path(temp)/"docker"
            fake.write_text("#!"+sys.executable+"\n"+'''import re,subprocess,sys,time
a=sys.argv[1:]
if a[0]=="info": print('{"OSType":"linux","SecurityOptions":["name=seccomp"],"ServerVersion":"stand-in"}')
elif a[0]=="run":
    time.sleep(.6)
    if "-c" in a: print("ISOLATION_PROBE_OK")
    else:
        src=next(re.search("src=([^,]+)",x).group(1) for x in a if x.startswith("type=bind"))
        sys.exit(subprocess.run([sys.executable,"-I",src+"/main.py"],timeout=20).returncode)
'''); fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
            with patch.dict(os.environ, PATH=temp+os.pathsep+os.environ["PATH"]):
                runner = DockerRunner("sha256:"+"0"*64); self.assertTrue(runner.probe().available)
                self.assertGreaterEqual(runner.startup_seconds, 1.2)
                verdicts = []
                for code in ("print(int(input())*2)", "import time;time.sleep(4)"):
                    folder, _ = runner.prepare(SourceUnit("s.py", "python", "x", "utf-8", code), Limits())
                    try: verdicts.append(runner.run(folder, b"4\n", Limits(time_seconds=.5)).result.verdict)
                    finally: runner.cleanup(folder)
                self.assertEqual(verdicts, ["accepted", "timeout"])


class FixtureSession(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name).resolve(); fixture_init(self.root)
        self.lab = Supervisor(self.root/"state", self.root/"models", self.root/"data", self.root/"evaluation")
        for ident, role in (("fixture-student", "student"), ("fixture-controller", "controller")):
            self.lab.register(dict(read(self.root/"register.json"), model_id=ident, role=role))
        self.lab.pipeline().prepare_data({"fixture_tokenizer": True})
        data = read(self.root/"data/prepared/controller/export.json"); suite = read(self.root/"evaluation/prepared/controller_diagnostics.json")
        rows = [r for r in data["records"] if r["split"] == "train"][:2]+[r for r in data["records"] if r["split"] == "validation"][:1]
        atomic(self.root/"data/small.json", dict(data, records=rows)); atomic(self.root/"evaluation/small.json", dict(suite, tasks=suite["tasks"][:1]))
        sealed = read(self.root/"evaluation/owned.json"); sealed["tasks"][0].update(id="sealed", family="sealed")
        atomic(self.root/"evaluation/sealed.json", sealed)
        study = {"controller_id": "fixture-controller", "dataset": "small.json", "diagnostics": "small.json", "config": {"mode": "fixture",
                 "hyperparameters": {"steps": 1, "sequence_length": 2048}, "budget": {"max_samples": 32, "max_tokens": 65536}}}
        student = dict(read(self.root/"fixture-run.json"))
        configs = self.root/"configs"; configs.mkdir()
        for name, body in (("controller-smoke", study), ("controller-study", study), ("student-athena", student), ("student-control", student),
                           ("protected-register", {"protocol_id": "sealed-v1", "path": "sealed.json", "split": "protected_test"})): atomic(configs/(name+".json"), body)
        self.session = pc_training.Session(self.lab, self.root, configs=configs, poll=.02)
        self.passing = {"evaluate": [False, True, False, False], "final_evaluate": [True, False]}

    def tearDown(self): pc_training.close_lab(self.lab); self.temp.cleanup()

    def execute(self):
        actual, session = self.lab._worker, self.session
        def worker(run_id, operation, **extra):  # The judge is a stand-in; fixture training and reload are real.
            if operation == "compiler_network":
                return {"tasks": [{"task_id": "length_test", "valid": True, "passed": True, "code": "print(0)\n", "compiler_tool": {"attempted": True, "repaired": True}}],
                        "metrics": {"evaluated": 1, "valid": 1, "passing": 1, "pass_at_1": 1.0, "fixture": True},
                        "compiler_network": {"weights": {}, "summary": {"train_drafts": 4, "validation_drafts": 9, "network_correct": 8, "compiler_only_correct": 6, "decides": "network"}}}
            if operation not in self.passing: return actual(run_id, operation, **extra)
            if operation == "final_evaluate" and self.passing[operation][0] is None: raise ValueError("ISOLATION_UNAVAILABLE")
            ok = self.passing[operation].pop(0); ident = "length_test" if operation == "evaluate" else "sealed"
            return {"tasks": [{"task_id": ident, "valid": True, "passed": ok, "code": "print(0)\n"}],
                    "metrics": {"evaluated": 1, "valid": 1, "passing": int(ok), "pass_at_1": float(ok), "fixture": True}}
        def preflight(run_id):
            atomic(self.lab.store.path(run_id, "control.json"), {"action": "run"}); return {"ready": True}
        controller = session.controller
        # A fixture cannot generate a plan, so both student runs use the fixed plan here.
        with patch.object(self.lab, "preflight", side_effect=preflight), patch.object(self.lab, "_worker", side_effect=worker), \
             patch.object(session, "judge_ready", return_value=True), patch.object(session, "models"), patch.object(session, "data"), patch.object(session, "controller", side_effect=lambda: controller() and None):
            return pc_training.execute(session, {"gpu": "fixture"})

    def test_full_session_writes_labelled_results_and_resumes_without_retraining(self):
        result = self.execute()
        self.assertEqual((result["status"], result["error"]), ("complete", None), result["notes"])
        self.assertEqual(result["students"]["student_athena"]["delta"], 1.0)
        self.assertEqual(result["students"]["student_athena"]["sealed_test"]["metrics"]["passing"], 1)
        page = Path(result["results_page"]).read_text(encoding="utf-8")
        self.assertIn("SYNTHETIC FIXTURE", page); self.assertIn("| Student, ATHENA-directed | 0 / 1 | 1 / 1 |", page)
        self.assertIn("8 of 9 unseen practice drafts", page); self.assertIn("This could be chance", page); self.assertIn("share one sealed test", page)
        self.assertEqual(result["students"]["student_control"]["sealed_test"], result["students"]["student_athena"]["sealed_test"])
        runs = len(self.lab.store.list()); again = self.execute()
        self.assertEqual((again["status"], len(self.lab.store.list())), ("complete", runs))

    def test_failed_student_run_is_reported_as_incomplete(self):
        self.passing["evaluate"] = []
        result = self.execute()
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["students"]["student_control"]["state"], "FAILED"); self.assertTrue(result["notes"])


    def test_failed_sealed_test_is_never_shown_as_complete(self):
        self.passing["final_evaluate"] = [None, None]; result = self.execute(); page = Path(result["results_page"]).read_text(encoding="utf-8")
        self.assertEqual(result["status"], "complete_except_sealed_test"); self.assertIn("FAILED: ISOLATION_UNAVAILABLE", page); self.assertIn("one-time", " ".join(result["notes"]))

    def test_sealed_test_is_not_spent_while_the_judge_is_down(self):
        run = {"run_id": "run_x", "state": "COMPLETE"}
        with patch.object(self.session, "run_of", side_effect=lambda key: run if key == "student_athena" else None), patch.object(self.session, "judge_ready", return_value=False), \
             patch.object(self.session.pipeline, "final_evaluate") as spent, self.assertRaisesRegex(ValueError, "ISOLATION_UNAVAILABLE"): self.session.final("student_athena")
        spent.assert_not_called()

    def test_unusable_controller_plan_falls_back_to_labelled_rules(self):
        actual = self.session.student
        def student(key, name, teacher=None, rules=False):
            if key != "student_athena": return actual(key, name, teacher, rules)
            ident = self.lab.create(self.session.config(name))["run_id"]; self.session.save(**{key: ident})
            return self.lab.store.update(ident, "run_failed", {}, state="FAILED", error="CONTROLLER_PLAN_INVALID")
        with patch.object(self.session, "student", side_effect=student): result = self.execute()
        page = Path(result["results_page"]).read_text(encoding="utf-8")
        self.assertEqual(result["status"], "complete", result["notes"]); self.assertIn("| Student, data-scientist rules | 0 / 1 | 1 / 1 |", page); self.assertIn("not an ATHENA-directed result", page)
        plan = self.lab.store.get(self.session.state["student_rules"])["plan"]; self.assertTrue(plan["rationale"].startswith("Data-scientist rules, not the controller")); self.assertEqual(plan["direction"], "manual_fixed_plan")
        self.assertEqual(result["students"]["student_athena"]["error"], "CONTROLLER_PLAN_INVALID")
        runs = len(self.lab.store.list()); again = self.execute()
        self.assertEqual((again["status"], len(self.lab.store.list())), ("complete", runs)); self.assertIn("not an ATHENA-directed result", " ".join(again["notes"]))

    def test_unfinished_dataset_is_set_aside_and_rebuilt(self):
        good = {"controller": {"export": {"records": 74}}, "student": {"export": {"records": 9}}}
        folders = [self.root/"data/pc", self.root/"evaluation/pc"]
        def build(manifest):
            def prepare(body):
                for f in folders: f.mkdir()
                atomic(folders[0]/"manifest.json", manifest); atomic(folders[0]/"student/source.json", {"records": [{"id": "gcd_pair", "split": "train", "training_eligible": False}]})
            return prepare
        with patch.object(self.session, "config", return_value={"name": "pc"}), patch.object(self.session.pipeline, "prepare_data", side_effect=build(dict(good, student={"export": None}))) as prepare:
            with self.assertRaisesRegex(ValueError, "DATASET_NOT_TRAINABLE"): self.session.data()
            self.assertIn("gcd_pair", self.session.state["notes"][-1])
            prepare.side_effect = build(good); self.session.data(); self.session.data(); self.assertEqual(prepare.call_count, 2)
            self.session.save(data_name="older", student_control="run_old"); self.session.data()
            self.assertNotIn("student_control", self.session.state); self.assertIn("trained again", self.session.state["notes"][-1])
        self.assertEqual(self.session.state["data"], {"controller": 74, "student": 9}); self.assertEqual(len(list((self.root/"data").glob("pc.unfinished-*"))), 1)

    def test_a_step_that_dies_silently_stops_the_wait_and_any_crash_is_reported(self):
        with patch.object(pc_training, "IDLE_SECONDS", .1), self.assertRaisesRegex(ValueError, "STEP_STOPPED_WITHOUT_RESULT"): self.session.wait(lambda: {"state": "APPROVED"}, {"COMPLETE"})
        with patch.object(self.session, "models", side_effect=KeyError("x")): result = pc_training.execute(self.session, {})
        self.assertEqual((result["status"], result["error"]), ("incomplete", "PC_TRAINING_STEP_FAILED_KEYERROR")); self.assertTrue(Path(result["results_page"]).is_file())


class OwnerApproval(unittest.TestCase):
    def test_nothing_is_opened_without_the_typed_word(self):
        with tempfile.TemporaryDirectory() as temp:
            result = pc_training.run(temp, "sha256:"+"0"*64, "")
            self.assertEqual((result["status"], result["training_started"]), ("needs_owner_approval", False)); self.assertEqual(list(Path(temp).iterdir()), [])
            self.assertEqual(pc_training.run(temp, "sha256:"+"0"*64, "TRAIN")["status"], "blocked")


@unittest.skipUnless(HAS_ML, "needs the PC's ML packages")
class TinyRealBackend(unittest.TestCase):
    """Random weights, a few thousand parameters: proves the PyTorch/PEFT path runs, not that learning helps."""
    def test_train_save_reload_generate(self):
        import torch
        from tokenizers import Tokenizer, models, pre_tokenizers
        from transformers import LlamaConfig, LlamaForCausalLM, PreTrainedTokenizerFast
        from training_lab.runtime import generator, train
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve(); base = root/"base"
            vocab = {c: i for i, c in enumerate(["<pad>", "<end>", "<unk>", "\n"]+[chr(i) for i in range(32, 127)])}
            raw = Tokenizer(models.WordLevel(vocab, unk_token="<unk>")); raw.pre_tokenizer = pre_tokenizers.Split("", "isolated")
            tokenizer = PreTrainedTokenizerFast(tokenizer_object=raw, pad_token="<pad>", eos_token="<end>", unk_token="<unk>"); tokenizer.save_pretrained(base)
            LlamaForCausalLM(LlamaConfig(vocab_size=len(vocab), hidden_size=32, intermediate_size=64, num_hidden_layers=2, num_attention_heads=2,
                                         max_position_embeddings=512, pad_token_id=0, eos_token_id=1, bos_token_id=None)).save_pretrained(base, safe_serialization=True)
            atomic(root/"data.json", {"records": [{"split": s, "prompt": p, "answer": a} for s, p, a in (("train", "Add.", "print(1)"), ("validation", "Sub.", "print(2)"))]})
            for device in ["cpu"]+(["cuda"] if torch.cuda.is_available() else []):
                hp = {"steps": 2, "learning_rate": .01, "rank": 2, "sequence_length": 256, "target_modules": ["q_proj", "v_proj"], "device": device,
                      "micro_batch_size": 1, "gradient_accumulation_steps": 2, "save_every": 1, "eval_every": 1}
                job = {"config": {"mode": "local_peft", "model_id": "tiny", "seed": 1, "hyperparameters": hp, "budget": {"max_tokens": 10000, "max_memory_bytes": 8589934592}},
                       "base": str(base), "base_fingerprint": fingerprint(base), "dataset": str(root/"data.json"), "dataset_hash": digest(read(root/"data.json")),
                       "adapter": str(root/device/"adapter")}
                events = []; manifest = train(job, lambda kind, payload: events.append(kind), lambda: True)
                self.assertTrue(manifest["parameters_changed"]); self.assertEqual(events.count("optimizer_step"), 2)
                write = generator(dict(job, load_adapter=job["adapter"])); self.assertIsInstance(write("Add.", 4), str)
                self.assertEqual(manifest["decoding"]["repetition_penalty"], 1.0); state = write.hidden("Add.", "print(1)"); self.assertEqual(len(state), 32); self.assertEqual(state, write.hidden("Add.", "print(1)"))
                self.assertNotEqual(state, write.hidden("Add.", "print(2)"))


if __name__ == "__main__": unittest.main()
