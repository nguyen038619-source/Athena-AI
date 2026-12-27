"""Local MCP bridge: an AI agent drives ATHENA over stdin/stdout. No API key, no network port."""
import datetime
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
RECORDED = ROOT/"teacher_model/harness/adaptive_run/report.json"
VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
BRANCHES = {"base": "before_training", "guided": "athena_round_one", "uniform": "plain_round_one",
            "guided_second": "athena_round_two", "uniform_second": "plain_round_two"}
MAX_MESSAGE = 1048576


def tool(name, description, properties=None, required=(), read_only=True):
    return {"name": name, "description": description, "annotations": {"readOnlyHint": read_only},
            "inputSchema": {"type": "object", "properties": properties or {}, "required": list(required), "additionalProperties": False}}


GOAL = {"goal": {"type": "string", "minLength": 1, "maxLength": 512, "description": "What the student should learn, in plain words."}}
RUN = {"run_id": {"type": "string", "description": "ID returned when the run started."}}
TOOLS = [
    tool("bridge_status", "Show which local models are connected and whether the owner allowed training."),
    tool("recorded_results", "Read the saved before/after scores of the coding student. Trains nothing."),
    tool("check_code", "Analyze Python or C++ code with CodeJudge. The code is never run, so correctness is not proven.",
         {"code": {"type": "string", "minLength": 1, "maxLength": 65536}, "language": {"type": "string", "enum": ["python", "cpp"]}}, ("code", "language")),
    tool("plan_training", "Test the local student and let the local teacher choose a lesson. Changes no weights. Returns a run ID.", GOAL, ("goal",), False),
    tool("train_student", "Train new adapters for the local student. Works only if the owner started the bridge with --allow-training.",
         dict(GOAL, second_round={"type": "boolean", "description": "Train a second round chosen from the first round's results."}), ("goal",), False),
    tool("run_status", "Check a planning or training run and read its scores.", RUN, ("run_id",)),
]


def scores(report):
    result = {}
    for key, name in BRANCHES.items():
        if key in report:
            skills = report[key]["skills"]
            result[name] = {"tasks_solved": report[key]["tasks"], "tasks_total": sum(total for _, total in skills.values()), "skills": skills}
    return result


class Bridge:
    def __init__(self, teacher=None, student=None, allow_training=False, runs=None):
        for path in (teacher, student):
            if path and not Path(path).is_file(): raise ValueError("MODEL_FILE_NOT_FOUND")
        self.teacher, self.student = (str(Path(p).resolve()) if p else None for p in (teacher, student))
        self.allow_training, self.runs = allow_training, Path(runs or ROOT/"runs").resolve()
        self.process = self.active = None

    def busy(self): return self.process is not None and self.process.poll() is None

    def bridge_status(self):
        return {"student": Path(self.student).name if self.student else None, "teacher": Path(self.teacher).name if self.teacher else None,
                "training_allowed_by_owner": self.allow_training, "active_run": self.active if self.busy() else None, "api_key_needed": False}

    def recorded_results(self):
        report = json.loads(RECORDED.read_text(encoding="utf8"))
        return {"goal": report["goal"], "scores": scores(report), "promoted": report["promoted"],
                "limits": "One small trial on 12 reused test tasks. It does not show that ATHENA beats plain training."}

    def check_code(self, code, language):
        import hashlib
        from . import integrations  # noqa: F401  (makes CodeJudge importable)
        from codejudge import AnalysisRequest, SourceUnit, analyze
        from codejudge.reporting import report_dict
        source = SourceUnit("agent-source."+("py" if language == "python" else "cpp"), language, hashlib.sha256(code.encode()).hexdigest(), "utf-8", code)
        return {"report": report_dict(analyze(AnalysisRequest(source))), "code_was_run": False, "correctness_verified": False}

    def start(self, goal, extra=()):
        if not self.teacher or not self.student: raise ValueError("START_THE_BRIDGE_WITH_TEACHER_AND_STUDENT_PATHS")
        if self.busy(): raise ValueError("ANOTHER_RUN_IS_ACTIVE")
        if not goal.strip(): raise ValueError("INVALID_GOAL")
        run_id = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self.runs.mkdir(parents=True, exist_ok=True)
        # An argument list, never a shell string; "--goal=" keeps a goal that starts with a dash from becoming an option.
        command = [sys.executable, "-m", "training_lab", "teach", "--teacher", self.teacher, "--student", self.student,
                   "--goal="+goal, "--output", str(self.runs/run_id), *extra]
        with open(self.runs/(run_id+".log"), "wb") as log:
            self.process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        self.active = run_id
        return {"run_id": run_id, "state": "running", "next": "Call run_status with this run_id."}

    def plan_training(self, goal): return self.start(goal)

    def train_student(self, goal, second_round=False):
        if not self.allow_training: raise ValueError("OWNER_HAS_NOT_ALLOWED_TRAINING")
        return self.start(goal, ("--train", "--second-pass") if second_round else ("--train",))

    def run_status(self, run_id):
        if not re.fullmatch(r"\d{8}-\d{6}-\d{6}", run_id) or not (self.runs/(run_id+".log")).is_file(): raise ValueError("RUN_NOT_FOUND")
        code = self.process.poll() if run_id == self.active else None
        state = ("running" if code is None else "completed" if code == 0 else "failed") if run_id == self.active else "from_earlier_session"
        result = {"run_id": run_id, "state": state}
        path = self.runs/run_id/"report.json"
        try: report = json.loads(path.read_text(encoding="utf8")) if path.is_file() else {}
        except ValueError: report = {}  # The run is writing this file right now.
        for key in ("goal", "teacher_choice", "second_choice", "promoted"):
            if key in report: result[key] = report[key]
        result["scores"] = scores(report)
        if state == "failed": result["log_tail"] = (self.runs/(run_id+".log")).read_text(encoding="utf8", errors="replace")[-1500:]
        return result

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
        if self.busy():
            self.process.terminate()
            try: self.process.wait(timeout=10)
            except subprocess.TimeoutExpired: self.process.kill(); self.process.wait()


def failure(ident, code, text): return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": text}}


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
