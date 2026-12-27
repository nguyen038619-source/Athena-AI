import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from training_lab import mcp_bridge
from training_lab.mcp_bridge import Bridge, serve


def talk(bridge, *messages):
    out = io.BytesIO()
    serve(bridge, io.BytesIO(b"".join(m if isinstance(m, bytes) else json.dumps(m).encode()+b"\n" for m in messages)), out)
    return [json.loads(line) for line in out.getvalue().splitlines()]


def rpc(method, ident=1, **params): return {"jsonrpc": "2.0", "id": ident, "method": method, "params": params}


class BridgeTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup); self.root = Path(folder.name)
        self.model = self.root/"model.gguf"; self.model.write_bytes(b"not a model")

    def call(self, bridge, tool, **arguments):
        result = bridge.handle(rpc("tools/call", name=tool, arguments=arguments))["result"]
        return result["isError"], json.loads(result["content"][0]["text"])

    def test_real_process_needs_no_key(self):
        env = {k: v for k, v in os.environ.items() if "KEY" not in k and "TOKEN" not in k}
        text = "".join(json.dumps(m)+"\n" for m in (rpc("initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "t", "version": "1"}),
            {"jsonrpc": "2.0", "method": "notifications/initialized"}, rpc("tools/list", 2), rpc("tools/call", 3, name="recorded_results", arguments={})))
        done = subprocess.run([sys.executable, "-m", "training_lab", "mcp"], input=text, capture_output=True, text=True, env=env, cwd=mcp_bridge.ROOT, timeout=30)
        replies = [json.loads(line) for line in done.stdout.splitlines()]
        self.assertEqual([r["id"] for r in replies], [1, 2, 3])
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual({t["name"] for t in replies[1]["result"]["tools"]}, {t["name"] for t in mcp_bridge.TOOLS})
        data = json.loads(replies[2]["result"]["content"][0]["text"])
        self.assertEqual((data["scores"]["before_training"]["tasks_solved"], data["scores"]["athena_round_two"]["tasks_solved"]), (0, 4))

    def test_chats_folder_option(self):
        text = json.dumps(rpc("tools/call", name="chat", arguments={"message": "hello"}))+"\n"
        done = subprocess.run([sys.executable, "-m", "training_lab", "mcp", "--chats", str(self.root/"chats")], input=text, capture_output=True, text=True, cwd=mcp_bridge.ROOT, timeout=30)
        reply = json.loads(json.loads(done.stdout)["result"]["content"][0]["text"])
        self.assertEqual([p.stem for p in (self.root/"chats").iterdir()], [reply["chat_id"]])

    def test_bad_messages(self):
        replies = talk(Bridge(), b"{bad\n", [], rpc("nope", 5), rpc("ping", 6))
        self.assertEqual([r.get("error", {}).get("code") for r in replies], [-32700, -32600, -32601, None])

    def test_code_is_checked_not_run(self):
        marker = self.root/"ran"
        bad, data = self.call(Bridge(), "check_code", code=f"open({str(marker)!r}, 'w')", language="python")
        self.assertFalse(bad); self.assertFalse(data["code_was_run"]); self.assertFalse(marker.exists())

    def test_training_needs_the_owner(self):
        bridge = Bridge(self.model, self.model, runs=self.root/"runs")
        self.assertEqual(self.call(bridge, "train_student", goal="Learn gradients"), (True, {"error": "OWNER_HAS_NOT_ALLOWED_TRAINING"}))
        self.assertIsNone(bridge.process)
        self.assertEqual(self.call(Bridge(), "plan_training", goal="x")[1]["error"], "START_THE_BRIDGE_WITH_TEACHER_AND_STUDENT_PATHS")

    def test_rejects_bad_arguments(self):
        for name, args in (("plan_training", {"goal": "x", "teacher": "/etc/passwd"}), ("plan_training", {"goal": 3}), ("close", {}),
                           ("check_code", {"code": "x", "language": "bash"}), ("run_status", {"run_id": "../secret"})):
            with self.subTest(name=name, args=args): self.assertTrue(self.call(Bridge(), name, **args)[0])

    def test_run_command_and_result(self):
        bridge, seen = Bridge(self.model, self.model, True, self.root/"runs"), []
        real = subprocess.Popen
        def fake(command, **options):
            seen.append(command); folder = command[command.index("--output")+1]
            code = "import sys,json,pathlib as p;d=p.Path(sys.argv[1]);d.mkdir();(d/'report.json').write_text(json.dumps({'base':{'tasks':1,'skills':{'errors':[1,2]}},'promoted':False}))"
            return real([sys.executable, "-c", code, folder], **options)
        with mock.patch.object(mcp_bridge.subprocess, "Popen", fake):
            bad, started = self.call(bridge, "train_student", goal="--train; rm x", second_round=True)
        self.assertFalse(bad)
        self.assertIn("--goal=--train; rm x", seen[0]); self.assertEqual(seen[0][-2:], ["--train", "--second-pass"])
        bridge.process.wait(timeout=20)
        _, status = self.call(bridge, "run_status", run_id=started["run_id"])
        self.assertEqual((status["state"], status["scores"]["before_training"]["tasks_solved"]), ("completed", 1))

    def test_training_runs_in_checked_rounds(self):
        bridge = Bridge(self.model, self.model, True, self.root/"runs"); seen = []
        with mock.patch.object(bridge, "start", lambda goal, extra=(): seen.append(extra)): bridge.train_student("Learn errors")
        self.assertEqual(seen, [("--train", "--improve")])
        def check(n): return {"tasks": n, "cases": 0, "skills": {"errors": [n, 12]}}
        report = {"rounds": [{"round": 1, "focus": "errors", "kept": "a", "candidates": [{"check": check(9), "kept": False}, {"check": check(5), "kept": True}]},
                             {"round": 2, "focus": "balanced", "kept": False, "candidates": [{"check": None, "kept": False}]}, {"round": 3, "focus": "errors", "kept": None, "candidates": []}],
                  "best": "a", "plan": {}, "goal": "Learn errors"}
        name = "20260101-000000-000000"; folder = self.root/"runs"/name; folder.mkdir(parents=True)
        def status(**more): (folder/"report.json").write_text(json.dumps(dict(report, **more))); return bridge.run_status(name)
        (self.root/"runs"/(name+".json")).write_text(json.dumps({"goal": "Learn errors", "training": True}))
        now = status()
        self.assertEqual([tuple(r.values()) for r in now["rounds"]], [(1, "errors", 5, 12, True), (2, "balanced", 0, 0, False), (3, "errors", 0, 0, None)])
        self.assertEqual((now["best"], now["stage"], status(stopped_because="round_limit")["stage"]), ("a", "training", "final_test"))

    def test_agent_tools_are_exposed(self):
        with tempfile.TemporaryDirectory() as folder:
            bridge = Bridge(chats=Path(folder)/"chats")
            self.assertEqual(len({t["name"] for t in mcp_bridge.TOOLS}), len(mcp_bridge.TOOLS))
            self.assertEqual(self.call(bridge, "save_note", text="hi"), (False, {"saved": True, "notes": 1})); self.assertTrue((Path(folder)/"notes.json").is_file())
            self.assertTrue(self.call(bridge, "test_answer", task="prediction range", expression="max(p)-min(p)")[1]["passed"])
            self.assertEqual(self.call(bridge, "lesson_preview", skill="cooking"), (True, {"error": "INVALID_ARGUMENTS"}))

    def test_recorded_lessons(self):
        first, second = self.call(Bridge(), "recorded_results")[1]["training"]
        self.assertEqual((first["focus"], first["steps"], first["values"], second["focus"], second["values"]), ("balanced", 160, 21440, "gradients", 42880))
        self.assertLess(first["loss_end"], first["loss_start"]); self.assertLess(second["loss_end"], second["loss_start"])

    def test_recorded_tasks_match_the_scores(self):
        data = self.call(Bridge(), "recorded_tasks")[1]["stages"]
        self.assertEqual([sum(r["passed"] for r in data[n]) for n in ("before_training", "athena_round_one", "athena_round_two", "plain_round_two")], [0, 2, 4, 3])

    def test_stop_and_history(self):
        bridge = Bridge(self.model, self.model, runs=self.root/"runs"); real = subprocess.Popen
        self.assertEqual(self.call(bridge, "list_runs")[1], {"runs": []})
        with mock.patch.object(mcp_bridge.subprocess, "Popen", lambda c, **o: real([sys.executable, "-c", "import time;time.sleep(60)"], **o)):
            run = self.call(bridge, "plan_training", goal="Learn errors")[1]["run_id"]
        self.assertEqual(self.call(bridge, "run_status", run_id=run)[1]["stage"], "choosing_a_lesson")
        self.assertEqual(self.call(bridge, "stop_run", run_id=run)[1]["state"], "stopped")
        self.assertEqual(self.call(bridge, "stop_run", run_id=run)[1]["error"], "RUN_NOT_ACTIVE")
        later = Bridge(runs=self.root/"runs")
        self.assertEqual(self.call(later, "list_runs")[1]["runs"], [{"run_id": run, "state": "stopped", "training": False, "goal": "Learn errors"}])

    @unittest.skipIf(os.name == "nt", "POSIX signals")
    def test_terminated_bridge_stops_its_run(self):
        pid = self.root/"pid"
        script = ("import signal,sys;from training_lab import mcp_bridge as m;signal.signal(signal.SIGTERM,m.interrupted);"
                  "b=m.Bridge(sys.argv[1],sys.argv[1],runs=sys.argv[2]);"
                  "b.command=lambda *a:[sys.executable,'-c','import os,sys,time;open(sys.argv[1],\"w\").write(str(os.getpid()));time.sleep(60)',sys.argv[3]];m.serve(b)")
        with subprocess.Popen([sys.executable, "-c", script, str(self.model), str(self.root/"runs"), str(pid)], cwd=mcp_bridge.ROOT,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
            process.stdin.write(json.dumps(rpc("tools/call", name="plan_training", arguments={"goal": "x"})).encode()+b"\n"); process.stdin.flush(); process.stdout.readline()
            deadline = time.monotonic()+20
            while not (pid.exists() and pid.read_text()) and time.monotonic() < deadline: time.sleep(.02)
            process.terminate(); process.wait(timeout=20)
        with self.assertRaises(ProcessLookupError): os.kill(int(pid.read_text()), 0)

    def test_one_run_at_a_time_and_stops_on_close(self):
        bridge = Bridge(self.model, self.model, runs=self.root/"runs"); real = subprocess.Popen
        with mock.patch.object(mcp_bridge.subprocess, "Popen", lambda c, **o: real([sys.executable, "-c", "import time;time.sleep(60)"], **o)):
            self.assertFalse(self.call(bridge, "plan_training", goal="a")[0])
            self.assertEqual(self.call(bridge, "plan_training", goal="b")[1]["error"], "ANOTHER_RUN_IS_ACTIVE")
        bridge.close(); self.assertFalse(bridge.busy())


if __name__ == "__main__": unittest.main()
