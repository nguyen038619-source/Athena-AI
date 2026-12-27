import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from training_lab import chat, mcp_bridge
from training_lab.mcp_bridge import Bridge

ECHO = "import json,sys\nfor line in sys.stdin: print(json.dumps({'text': str(len(json.loads(line)))}), flush=True)"


class ChatTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup); self.root = Path(folder.name)
        self.model = self.root/"m.gguf"; self.model.write_bytes(b"x")

    def bridge(self, teacher=None, student=None, allow=False):
        bridge = Bridge(teacher, student, allow, self.root/"runs", self.root/"chats"); self.addCleanup(bridge.close)
        return bridge

    def sleeper(self, started=None):
        real = subprocess.Popen
        def fake(command, **options):
            if started is not None: started.append(command)
            return real([sys.executable, "-c", "import time;time.sleep(60)"], **options)
        return mock.patch.object(mcp_bridge.subprocess, "Popen", fake)

    def error(self, bridge, name, **arguments):
        with self.assertRaises(ValueError) as caught: bridge.call(name, arguments)
        return str(caught.exception)

    def test_intents(self):
        for text, expected in (("Show my results", "results"), ("did it learn?", "results"), ("Teach it gradients", "train"), ("can you train it on statistics?", "train"),
                               ("Plan a lesson on errors", "plan"), ("stop", "stop"), ("stop the training!", "stop"), ("How's it going?", "status"), ("how is the training going?", "status"),
                               ("Show past runs", "runs"), ("hello", "help"), ("What can you do?", "help"), ("How does training work?", "open"), ("What is a gradient?", "open"),
                               ("Show the answers", "answers"), ("What is the answer to life?", "open"), ("def f(x):\n    return x", "code"), ("```cpp\nint main(){}\n```", "code"),
                               ("#include <vector>\nint main() { return 0; }", "code"), ("Check my code", "ask_code"), ("choose model files", "models"), ("I want to learn, if possible", "train")):
            with self.subTest(text=text): self.assertEqual(chat.intent(text), expected)

    def test_works_without_models(self):
        bridge = self.bridge()
        results = bridge.chat("Show my results")
        self.assertEqual(results["scores"]["athena_round_two"]["tasks_solved"], 4); self.assertIn("too small", results["note"])
        self.assertIn("4", str(bridge.chat("show the answers")["code"].count("\n\n")+1))
        self.assertIn("Line 4", bridge.chat("def d(a):\n  o=[]\n  for x in a:\n    for y in a:\n      if x not in o: o.append(x)\n  return o")["text"])
        for text in ("Teach it gradients", "Why is the sky blue?"): self.assertEqual(bridge.chat(text)["card"], "models")

    def test_training_is_only_offered(self):
        bridge, started = self.bridge(self.model, self.model, True), []
        with self.sleeper(started), mock.patch.object(chat.Teacher, "ask", return_value="ok"):
            for text in ("Teach it gradients", "yes", "start", "confirm", "train it now, I approve"): bridge.chat(text)
            self.assertEqual((bridge.chat("Teach it gradients")["card"], started, bridge.process), ("confirm", [], None))
            self.assertEqual(bridge.chat("Plan a lesson on errors")["run"]["state"], "running")
        self.assertNotIn("--train", started[0])
        self.assertIn("busy", bridge.chat("Why?")["text"]); self.assertIn("already", bridge.chat("Teach it errors")["text"])
        self.assertEqual(bridge.chat("stop")["run"]["state"], "stopped")

    def test_local_teacher_history_is_per_chat(self):
        bridge = self.bridge(self.model)
        with mock.patch.object(chat.Teacher, "command", lambda self: [sys.executable, "-c", ECHO]):
            first = bridge.chat("Why?"); bridge.chat("Show my results", first["chat_id"])
            self.assertEqual([first["text"], bridge.chat("And then?", first["chat_id"])["text"], bridge.chat("Why?")["text"]], ["2", "4", "2"])
            process = bridge.talk.teacher.process
        bridge.close(); self.assertIsNotNone(process.returncode)
        self.assertNotEqual(bridge.chat("Why?").get("from"), "model")  # A fake file must never look like a real answer.

    def test_history_fits_the_context(self):
        pair = [{"role": "user", "text": "q"*1500}, {"role": "assistant", "text": "a"*1000, "from": "model"}]
        self.assertEqual(len(chat.model_turns(pair*5)), 4)

    def test_saved_chats(self):
        bridge = self.bridge()
        self.assertEqual(bridge.call("list_chats", {}), {"chats": []})
        first = bridge.call("chat", {"message": "Show my results  please, all of them, with every number"})
        self.assertLessEqual(len(first["title"]), 40); self.assertTrue(first["title"].startswith("Show my results please"))
        second = bridge.call("chat", {"message": "hello"})
        bridge.call("chat", {"message": "help", "chat_id": first["chat_id"]})
        later = self.bridge()  # A restarted app sees the same chats.
        self.assertEqual([c["chat_id"] for c in later.call("list_chats", {})["chats"]], [first["chat_id"], second["chat_id"]])
        opened = later.call("open_chat", {"chat_id": first["chat_id"]})
        self.assertEqual([m["role"] for m in opened["messages"]], ["user", "assistant"]*2)
        self.assertEqual((opened["title"], opened["messages"][1]["scores"]), (first["title"], first["scores"]))
        self.assertEqual(later.call("delete_chat", {"chat_id": first["chat_id"]}), {"deleted": True})
        self.assertEqual(self.error(later, "open_chat", chat_id=first["chat_id"]), "CHAT_NOT_FOUND")
        self.assertEqual(len(later.call("list_chats", {})["chats"]), 1)

    def test_bad_ids_and_corrupt_files(self):
        bridge = self.bridge(); good = bridge.chat("hello")["chat_id"]
        outside = self.root/"secret.json"; outside.write_text("{}")
        for ident in ("../secret", "", good+"\n", "x"): self.assertEqual(self.error(bridge, "delete_chat", chat_id=ident), "CHAT_NOT_FOUND")
        self.assertTrue(outside.exists())
        for number, text in enumerate(("{bad", "[]", '{"title":"t","updated":"u","messages":[1]}')): (self.root/f"chats/20260101-000000-00000{number}.json").write_text(text)
        self.assertEqual([c["chat_id"] for c in bridge.list_chats()["chats"]], [good])
        self.assertEqual(self.error(bridge, "chat", chat_id="20260101-000000-000000", message="hello"), "CHAT_NOT_FOUND")

    def test_failures_leave_the_chat_unchanged(self):
        bridge = self.bridge(); ident = bridge.chat("hello")["chat_id"]; before = (self.root/f"chats/{ident}.json").read_bytes()
        with mock.patch.object(bridge.talk, "reply", side_effect=ValueError("X")): self.assertEqual(self.error(bridge, "chat", chat_id=ident, message="hi"), "X")
        with mock.patch("training_lab.sessions.os.replace", side_effect=OSError), self.assertRaises(OSError): bridge.chat("hi", ident)
        self.assertEqual([p.read_bytes() for p in (self.root/"chats").iterdir()], [before])

    def test_confirm_trains_once(self):
        bridge, started = self.bridge(self.model, self.model, True), []
        ident = bridge.chat("Teach it gradients")["chat_id"]
        self.assertEqual(self.error(self.bridge(self.model, self.model), "confirm_training", chat_id=ident), "OWNER_HAS_NOT_ALLOWED_TRAINING")
        with self.sleeper(started):
            reply = bridge.call("confirm_training", {"chat_id": ident})
            self.assertEqual((reply["role"], reply["card"], reply["run"]["state"], reply["run"]["goal"]), ("assistant", "run", "running", "Teach it gradients"))
            self.assertEqual(self.error(bridge, "confirm_training", chat_id=ident), "NOTHING_TO_CONFIRM")
            bridge.stop_run(reply["run"]["run_id"])
            self.assertEqual(self.error(bridge, "confirm_training", chat_id=ident), "NOTHING_TO_CONFIRM")
        self.assertEqual(len(started), 1); self.assertIn("--train", started[0])
        self.assertEqual(bridge.open_chat(ident)["messages"][-1]["run"]["state"], "stopped")

    def test_unsaved_confirmation_stops_the_run(self):
        bridge = self.bridge(self.model, self.model, True); ident = bridge.chat("Teach it errors")["chat_id"]
        with self.sleeper(), mock.patch.object(bridge.chats, "save", side_effect=OSError), self.assertRaises(OSError): bridge.confirm_training(ident)
        self.assertFalse(bridge.busy())

    def test_a_lost_run_is_not_shown_as_running(self):
        bridge = self.bridge(self.model, self.model)
        with self.sleeper(): reply = bridge.chat("Plan a lesson on errors")
        bridge.close()
        for path in (self.root/"runs").iterdir(): path.unlink()
        self.assertEqual(json.loads((self.root/f"chats/{reply['chat_id']}.json").read_text())["messages"][1]["run"]["state"], "running")
        self.assertEqual(self.bridge().open_chat(reply["chat_id"])["messages"][1]["run"]["state"], "stopped")


if __name__ == "__main__": unittest.main()
