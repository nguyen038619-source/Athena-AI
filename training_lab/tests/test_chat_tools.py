import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock
from training_lab import chat_tools
from training_lab.chat_tools import LABELS, SPECS, STAGES, Toolbox
from training_lab.mcp_bridge import RECORDED, Bridge

RUN = "20261227-120000-000001"


class ToolboxTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup); self.root = Path(temp.name)
        self.bridge = Bridge(runs=self.root/"runs", chats=self.root/"chats"); self.box = Toolbox(self.bridge, self.root/"notes.json")

    def call(self, name, **arguments):
        result = self.box.call(name, arguments)
        self.assertLessEqual(len(json.dumps(result)), 1500, name)
        return result

    def code(self, name, **arguments):
        with self.assertRaises(ValueError) as caught: self.box.call(name, arguments)
        return str(caught.exception)

    def test_schema(self):
        self.assertEqual({s["name"] for s in SPECS}, set(LABELS))
        for name, arguments in (("look_at_task", {}), ("look_at_task", {"task": 5}), ("look_at_task", {"task": " "}), ("look_at_task", {"task": "x"*121}),
                                ("check_device", {"path": "/"}), ("lesson_preview", {"skill": "poetry"}), ("compare_rounds", {"first": "x", "second": "y"}), ("read_notes", [])):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "INVALID_ARGUMENTS"): self.box.call(name, arguments)
        for name in ("train_student", "load_notes", "__init__"): self.assertEqual(self.code(name), "UNKNOWN_TOOL")

    def test_recorded_run(self):
        weak = self.call("find_weak_spots")
        self.assertEqual((weak["tasks_solved"], weak["weakest_first"][0]["failed"]), (4, 2)); self.assertEqual(weak["near_misses"][0]["task"], "largest absolute prediction")
        self.assertEqual(self.call("find_weak_spots", stage="before_training")["near_misses"], [])
        change = self.call("compare_rounds", first="athena_round_one", second="athena_round_two")
        self.assertEqual((len(change["gained"]), len(change["lost"]), change["still_failing"]), (4, 2, 6))
        for name in {r["task"] for r in self.box.rows("before_training")}: self.assertEqual(self.call("look_at_task", task=name)["task"], name)
        self.assertEqual(self.call("look_at_task", task="gradient minimum")["task"], "minimum gradient")
        self.assertEqual(self.code("look_at_task", task="weather in Paris"), "TASK_NOT_FOUND")

    def test_lessons_are_not_test_tasks(self):
        tasks = {r["task"] for r in self.box.rows("before_training")}
        for skill in chat_tools.SKILLS:
            samples = self.call("lesson_preview", skill=skill)["samples"]
            self.assertTrue(samples); self.assertFalse(tasks & {s["exercise"] for s in samples})

    def test_answers_score_exactly_as_recorded(self):
        good = 0
        for stage in ("athena_round_one", "athena_round_two"):
            for row in self.box.rows(stage):
                try: result = self.call("test_answer", task=row["task"], expression=row["answer"][:512])
                except ValueError: self.assertEqual(row["correct"], 0, row); continue
                self.assertEqual((result["correct"], result["passed"]), (row["correct"], row["passed"]), row); good += result["passed"]
        self.assertEqual(good, 6)

    def test_answer_attacks(self):
        for bad in ("__import__('os').system('id')", "x.__class__", "().__class__", "open('/etc/passwd')", "eval('1')", "(lambda: 1)()", "'a'*99", "b'a'", "[1]*9", "{1:2}", "x if x else p",
                    "sum([x for a in x], x)", "sum(zip(x,x), zip(x,x)[0])", "print(1)", "f'{x}'", "(y:=5)", "[*x]", "_x", "zip(x, strict=True)", "x; p", "", "("*200, "getattr(x,'pop')", "1j", "None"):
            with self.subTest(bad=bad): self.assertIn(self.code("test_answer", task="minimum gradient", expression=bad or " "),
                                                      {"EXPRESSION_NOT_ALLOWED", "NOT_ONE_PYTHON_EXPRESSION", "EXPRESSION_REJECTED", "INVALID_ARGUMENTS"})
        start = time.monotonic()
        for heavy in ("9**9**9", "(10**2)**0.5**99", "[[[[a for a in x] for b in x] for c in x] for d in x]", "sum(sum(sum(a*b*c for a in x) for b in x) for c in x)", "zip(zip(x,x),zip(x,x))",
                      "list(sorted([[a for a in x] for b in x]))", "10000000000000*10000000000000", "1/0", "x[10**9]", "int(10**2*10**2)"):
            with self.subTest(heavy=heavy):
                try: self.assertFalse(self.call("test_answer", task="minimum gradient", expression=heavy)["passed"])
                except ValueError as error: self.assertIn(str(error), {"EXPRESSION_REJECTED", "ANSWER_TOO_SLOW"})
        self.assertLess(time.monotonic()-start, 60)
        with mock.patch.object(chat_tools, "SECONDS", 0): self.assertEqual(self.code("test_answer", task="minimum gradient", expression="min(g)"), "ANSWER_TOO_SLOW")

    def test_saved_runs(self):
        folder = self.root/"runs"/RUN; folder.mkdir(parents=True)
        self.assertEqual(self.code("find_weak_spots", run_id=RUN), "RUN_HAS_NO_TEST_ANSWERS")
        for bad in ("../../etc", "20261227-120000-000002"): self.assertEqual(self.code("find_weak_spots", run_id=bad), "RUN_NOT_FOUND")
        for name in ("report", "guided"): (folder/(name+".json")).write_text((RECORDED.parent/(name+".json")).read_text(encoding="utf8"), encoding="utf8")
        self.assertEqual((self.call("find_weak_spots", run_id=RUN)["stage"], self.call("find_weak_spots", run_id=RUN)["tasks_solved"]), ("athena_round_one", 2))
        for i in range(10, 18):
            other = self.root/"runs"/f"20261227-1200{i}-000001"; other.mkdir(); (other/"report.json").write_text((folder/"report.json").read_text())
        history = self.call("run_history"); self.assertTrue(history["cut"]); self.assertEqual(history["runs"][0]["solved"]["athena_round_two"], "4/12")

    def test_device(self):
        result = self.call("check_device"); self.assertFalse(result["ready"]); self.assertIn("not connected", result["verdict"])
        model = self.root/"m.gguf"; model.write_bytes(b"x"); self.bridge.teacher = self.bridge.student = str(model)
        with mock.patch.object(chat_tools.importlib.util, "find_spec", return_value=object()):
            for memory, ready in (((16e9, 8e9, 50e9), True), ((1e9, 1e9, 50e9), False), ((16e9, 8e9, 1e9), False), ((None, None, 50e9), False)):
                with mock.patch.object(chat_tools, "memory_and_disk", return_value=memory): self.assertEqual(self.call("check_device")["ready"], ready)

    def test_notes(self):
        self.assertEqual(self.call("read_notes"), {"notes": [], "saved": 0})
        for i in range(55): self.call("save_note", text=f"{i} "+"y"*250)
        self.call("save_note", text="54 "+"y"*250)
        notes = self.call("read_notes"); self.assertEqual((notes["saved"], notes["cut"]), (50, True)); self.assertTrue(notes["notes"][0]["text"].startswith("54 "))
        self.assertEqual(self.code("save_note", text="z"*301), "INVALID_ARGUMENTS")
        for broken in ("{", "{}", '[1, {"text": 5}]'):
            (self.root/"notes.json").write_text(broken); self.assertEqual(self.call("read_notes")["notes"], [])
        self.call("save_note", text="fresh"); self.assertEqual(self.call("read_notes")["saved"], 1); self.assertEqual(list(self.root.glob("*.tmp")), [])


if __name__ == "__main__": unittest.main()
