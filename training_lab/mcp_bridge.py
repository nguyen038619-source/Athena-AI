"""Local MCP bridge: an AI agent drives ATHENA over stdin/stdout. No API key, no network port."""
import datetime
import json
from pathlib import Path
import re
import subprocess
import sys
from .chat_tools import SPECS, Toolbox

ROOT = Path(__file__).resolve().parents[1]
RECORDED = ROOT/"teacher_model/harness/adaptive_run/report.json"
VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
BRANCHES = {"base": "before_training", "guided": "athena_round_one", "uniform": "plain_round_one",
            "guided_second": "athena_round_two", "uniform_second": "plain_round_two"}
MAX_MESSAGE = 1048576
RUN_ID = re.compile(r"\d{8}-\d{6}-\d{6}")


def tool(name, description, properties=None, required=(), read_only=True):
    return {"name": name, "description": description, "annotations": {"readOnlyHint": read_only},
            "inputSchema": {"type": "object", "properties": properties or {}, "required": list(required), "additionalProperties": False}}


GOAL = {"goal": {"type": "string", "minLength": 1, "maxLength": 512, "description": "What the student should learn, in plain words."}}
CHAT = {"chat_id": {"type": "string", "description": "ID of a saved chat."}}
RUN = {"run_id": {"type": "string", "description": "ID returned when the run started."}}
TOOLS = [
    tool("bridge_status", "Show which local models are connected and whether the owner allowed training."),
    tool("recorded_results", "Read the saved before/after scores of the coding student. Trains nothing."),
    tool("recorded_tasks", "Read every saved test answer of the student before and after each round. Trains nothing."),
    tool("chat", "Talk to ATHENA in plain words. It can show results, check pasted code, plan a lesson or stop a run. It never starts training. Leave out chat_id to begin a new chat.",
         dict(CHAT, message={"type": "string", "minLength": 1, "maxLength": 65536}), ("message",), False),
    tool("list_chats", "List the chats saved on this device, newest first."),
    tool("open_chat", "Read every message of a saved chat.", CHAT, ("chat_id",)),
    tool("delete_chat", "Permanently delete a saved chat. Its training runs are kept.", CHAT, ("chat_id",), False),
    tool("confirm_training", "Start the training offered in a chat's latest message. Works only if the owner started the bridge with --allow-training.", CHAT, ("chat_id",), False),
    tool("check_code", "Analyze Python code with CodeJudge. C++ comes back as inconclusive, because it needs isolation that isn't set up. The code is never run, so correctness is not proven.",
         {"code": {"type": "string", "minLength": 1, "maxLength": 65536}, "language": {"type": "string", "enum": ["python", "cpp"]}}, ("code", "language")),
    tool("plan_training", "Test the local student and let the local teacher choose a lesson. Changes no weights. Returns a run ID.", GOAL, ("goal",), False),
    tool("train_student", "Train new adapters for the local student in rounds. Each round is checked, and only improvements are kept. Works only if the owner started the bridge with --allow-training.",
         dict(GOAL, second_round={"type": "boolean", "description": "Run the older two-round comparison instead. It keeps both rounds and undoes nothing."}), ("goal",), False),
    tool("run_status", "Check a planning or training run and read its scores.", RUN, ("run_id",)),
    tool("list_runs", "List saved planning and training runs, newest first."),
    tool("stop_run", "Stop the active run. Files it already saved are kept.", RUN, ("run_id",), False),
    *SPECS,
]


def scores(report):
    result = {}
    for key, name in BRANCHES.items():
        if key in report:
            skills = report[key]["skills"]
            result[name] = {"tasks_solved": report[key]["tasks"], "tasks_total": sum(total for _, total in skills.values()), "skills": skills}
    return result


def lessons(report):
    """What each ATHENA round trained, with the average error over its first and last 20 steps."""
    return [{"focus": report[choice]["focus"], "steps": report[choice]["steps"], "values": report[loss]["parameters"],
             "loss_start": report[loss]["first20"], "loss_end": report[loss]["last20"]}
            for choice, loss in (("teacher_choice", "guided_loss"), ("second_choice", "guided_second_loss"))]


def progress(report):
    """Each round's lesson and check score. "kept" is None until the round is decided."""
    result = []
    for row in report["rounds"]:
        done = [c["check"] for c in row["candidates"] if c.get("check")]
        shown = next((c["check"] for c in row["candidates"] if c["kept"]), None) or (max(done, key=lambda c: (c["tasks"], c["cases"])) if done else None)
        result.append({"round": row["round"], "focus": row["focus"], "solved": shown["tasks"] if shown else 0,
                       "total": sum(count for _, count in shown["skills"].values()) if shown else 0, "kept": None if row["kept"] is None else bool(row["kept"])})
    return result


class Bridge:
    def __init__(self, teacher=None, student=None, allow_training=False, runs=None, chats=None, notes=None):
        for path in (teacher, student):
            if path and not Path(path).is_file(): raise ValueError("MODEL_FILE_NOT_FOUND")
        self.teacher, self.student = (str(Path(p).resolve()) if p else None for p in (teacher, student))
        self.allow_training, self.runs = allow_training, Path(runs or ROOT/"runs").resolve()
        self.process = self.active = None
        self.stopped = False
        from .chat import Chat
        from .sessions import Sessions
        self.talk, self.chats = Chat(self), Sessions(chats or ROOT/".athena/chats")
        self.toolbox = Toolbox(self, notes or self.chats.folder.parent/"notes.json")

    def busy(self): return self.process is not None and self.process.poll() is None

    def bridge_status(self):
        return {"student": Path(self.student).name if self.student else None, "teacher": Path(self.teacher).name if self.teacher else None,
                "training_allowed_by_owner": self.allow_training, "active_run": self.active if self.busy() else None, "api_key_needed": False}

    def recorded_results(self):
        report = json.loads(RECORDED.read_text(encoding="utf8"))
        return {"goal": report["goal"], "scores": scores(report), "promoted": report["promoted"], "training": lessons(report),
                "limits": "One small trial on 12 reused test tasks. It does not show that ATHENA beats plain training."}

    def recorded_tasks(self):
        stages = {}
        for key, name in BRANCHES.items():
            rows = json.loads((RECORDED.parent/(key+".json")).read_text(encoding="utf8"))
            stages[name] = [{field: row[field] for field in ("task", "skill", "answer", "correct", "passed")} for row in rows]
        return {"checks_per_task": 4096, "stages": stages}

    def chat(self, message, chat_id=None):
        if not message.strip(): raise ValueError("INVALID_ARGUMENTS")
        chat = self.chats.new(message) if chat_id is None else self.chats.load(chat_id)
        reply = self.talk.reply(message, chat["messages"])  # Nothing is saved if this fails.
        return self.remember(chat, {"role": "user", "text": message}, reply)

    def remember(self, chat, *messages):
        reply = dict(messages[-1], role="assistant")
        self.chats.save(dict(chat, messages=[*chat["messages"], *messages[:-1], reply]))
        return dict(reply, chat_id=chat["chat_id"], title=chat["title"])

    def list_chats(self): return {"chats": self.chats.list()}

    def open_chat(self, chat_id):
        chat = self.chats.load(chat_id)
        for message in chat["messages"]:
            run = message.get("run")
            if message.get("card") != "run" or not isinstance(run, dict): continue
            try: message["run"] = self.run_status(str(run.get("run_id")))
            except ValueError: message["run"] = dict(run, state="stopped") if run.get("state") == "running" else run
        return {key: chat[key] for key in ("chat_id", "title", "messages")}

    def delete_chat(self, chat_id):
        self.chats.delete(chat_id)
        return {"deleted": True}

    def confirm_training(self, chat_id):
        if not self.allow_training: raise ValueError("OWNER_HAS_NOT_ALLOWED_TRAINING")
        chat = self.chats.load(chat_id)
        offer = chat["messages"][-1] if chat["messages"] else {}
        if offer.get("card") != "confirm" or not isinstance(offer.get("goal"), str): raise ValueError("NOTHING_TO_CONFIRM")
        run_id = self.train_student(offer["goal"])["run_id"]
        try:
            return self.remember(chat, {"text": "Training started. I'll check each round and keep it only if the student gets better.", "card": "run", "run": self.run_status(run_id)})
        except BaseException:
            if self.busy(): self.stop_run(run_id)  # Without a saved reply, a retry could train twice.
            raise

    def check_code(self, code, language):
        import hashlib
        from . import integrations  # noqa: F401  (makes CodeJudge importable)
        from codejudge import AnalysisRequest, SourceUnit, analyze
        from codejudge.reporting import report_dict
        source = SourceUnit("agent-source."+("py" if language == "python" else "cpp"), language, hashlib.sha256(code.encode()).hexdigest(), "utf-8", code)
        return {"report": report_dict(analyze(AnalysisRequest(source))), "code_was_run": False, "correctness_verified": False}

    def command(self, run_id, goal, extra):
        # An argument list, never a shell string; "--goal=" keeps a goal that starts with a dash from becoming an option.
        return [sys.executable, "-m", "training_lab", "teach", "--teacher", self.teacher, "--student", self.student,
                "--goal="+goal, "--output", str(self.runs/run_id), *extra]

    def start(self, goal, extra=()):
        if not self.teacher or not self.student: raise ValueError("START_THE_BRIDGE_WITH_TEACHER_AND_STUDENT_PATHS")
        if self.busy(): raise ValueError("ANOTHER_RUN_IS_ACTIVE")
        if not goal.strip(): raise ValueError("INVALID_GOAL")
        run_id = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self.runs.mkdir(parents=True, exist_ok=True)
        self.talk.close()  # Free the teacher's memory before a run loads the models again.
        with open(self.runs/(run_id+".log"), "wb") as log:
            self.process = subprocess.Popen(self.command(run_id, goal, extra), cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        self.active, self.stopped = run_id, False
        (self.runs/(run_id+".json")).write_text(json.dumps({"goal": goal, "training": "--train" in extra}), encoding="utf8")
        return {"run_id": run_id, "state": "running", "next": "Call run_status with this run_id."}

    def plan_training(self, goal): return self.start(goal)

    def train_student(self, goal, second_round=False):
        if not self.allow_training: raise ValueError("OWNER_HAS_NOT_ALLOWED_TRAINING")
        return self.start(goal, ("--train", "--second-pass") if second_round else ("--train", "--improve"))

    def saved(self, path):
        try: return json.loads(path.read_text(encoding="utf8")) if path.is_file() else {}
        except ValueError: return {}  # The run is writing this file right now.

    def run_status(self, run_id):
        if not RUN_ID.fullmatch(run_id) or not ((self.runs/(run_id+".log")).is_file() or (self.runs/run_id).is_dir()): raise ValueError("RUN_NOT_FOUND")
        report, started = self.saved(self.runs/run_id/"report.json"), self.saved(self.runs/(run_id+".json"))
        training = started.get("training", "guided_loss" in report or "base" in report)
        if run_id == self.active:
            code = self.process.poll()
            state = "running" if code is None else "stopped" if self.stopped else "completed" if code == 0 else "failed"
        else: state = "completed" if ("promoted" if training else "plan") in report else "stopped"
        result = {"run_id": run_id, "state": state, "training": training, "goal": started.get("goal", report.get("goal", ""))}
        result["stage"] = "final_test" if "stopped_because" in report else "choosing_a_lesson" if "plan" not in report else "training" if training and "base" not in report else "final_test" if training else "planned"
        for key in ("teacher_choice", "second_choice", "promoted"):
            if key in report: result[key] = report[key]
        if "rounds" in report: result.update(rounds=progress(report), best=report.get("best"))
        result["scores"] = scores(report)
        log = self.runs/(run_id+".log")
        if state == "failed" and log.is_file(): result["log_tail"] = log.read_text(encoding="utf8", errors="replace")[-1500:]
        return result

    def list_runs(self):
        names = {p.name.split(".")[0] for p in self.runs.iterdir()} if self.runs.is_dir() else set()
        rows = [self.run_status(n) for n in sorted((n for n in names if RUN_ID.fullmatch(n)), reverse=True)[:50]
                if (self.runs/(n+".log")).is_file() or (self.runs/n).is_dir()]
        return {"runs": [{key: row[key] for key in ("run_id", "state", "training", "goal")} for row in rows]}

    def stop_run(self, run_id):
        if run_id != self.active or not self.busy(): raise ValueError("RUN_NOT_ACTIVE")
        self.stopped = True; self.close()
        return self.run_status(run_id)

    def call(self, name, arguments):
        spec = next((t for t in TOOLS if t["name"] == name), None)
        if spec is None: raise ValueError("UNKNOWN_TOOL")
        schema = spec["inputSchema"]
        if not isinstance(arguments, dict) or set(arguments)-set(schema["properties"]) or set(schema["required"])-set(arguments): raise ValueError("INVALID_ARGUMENTS")
        for key, value in arguments.items():
            rule = schema["properties"][key]
            if not isinstance(value, bool if rule["type"] == "boolean" else str): raise ValueError("INVALID_ARGUMENTS")
            if isinstance(value, str) and not rule.get("minLength", 0) <= len(value) <= rule.get("maxLength", 64): raise ValueError("INVALID_ARGUMENTS")
            if value not in rule.get("enum", [value]): raise ValueError("INVALID_ARGUMENTS")
        if spec in SPECS: return self.toolbox.call(name, arguments)
        return getattr(self, name)(**arguments)

    def handle(self, message):
        """Return the JSON-RPC reply, or None for a notification."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
            return failure(message.get("id") if isinstance(message, dict) else None, -32600, "Invalid request")
        if "id" not in message: return None
        ident, method, params = message["id"], message["method"], message.get("params") or {}
        if not isinstance(params, dict): return failure(ident, -32602, "Invalid params")
        if method == "initialize":
            asked = params.get("protocolVersion")
            result = {"protocolVersion": asked if asked in VERSIONS else VERSIONS[0], "capabilities": {"tools": {}},
                      "serverInfo": {"name": "athena", "version": "0.1.0"}}
        elif method == "ping": result = {}
        elif method == "tools/list": result = {"tools": TOOLS}
        elif method == "tools/call":
            try: value, bad = self.call(params.get("name"), params.get("arguments") or {}), False
            except ValueError as error: value, bad = {"error": str(error) if re.fullmatch(r"[A-Z_]+", str(error)) else "TOOL_FAILED"}, True
            except Exception: value, bad = {"error": "TOOL_FAILED"}, True
            result = {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}], "isError": bad}
        else: return failure(ident, -32601, "Method not found")
        return {"jsonrpc": "2.0", "id": ident, "result": result}

    def close(self):
        self.talk.close()
        if self.busy():
            self.process.terminate()
            try: self.process.wait(timeout=10)
            except subprocess.TimeoutExpired: self.process.kill(); self.process.wait()


def failure(ident, code, text): return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": text}}


def interrupted(*_): raise KeyboardInterrupt


def serve(bridge, source=None, sink=None):
    source, sink = source or sys.stdin.buffer, sink or sys.stdout.buffer
    try:
        while line := source.readline(MAX_MESSAGE+1):
            if len(line) > MAX_MESSAGE: break  # Refuse to resynchronize inside an oversized message.
            if not line.strip(): continue
            try: reply = bridge.handle(json.loads(line))
            except (ValueError, RecursionError): reply = failure(None, -32700, "Parse error")
            if reply is not None:
                sink.write(json.dumps(reply).encode()+b"\n"); sink.flush()
    except (KeyboardInterrupt, BrokenPipeError): pass
    finally: bridge.close()


def show_results():
    data = Bridge().recorded_results()
    print("Goal: "+data["goal"]+"\n\nTest tasks solved")
    for name, row in data["scores"].items():
        print(f"  {name.replace('_', ' '):18} {'#'*row['tasks_solved']:12} {row['tasks_solved']}/{row['tasks_total']}")
    print("\n"+data["limits"])
