"""Chat behind the app. Fixed rules handle ATHENA's own actions; the local teacher answers everything else."""
import ast
import json
import re
import subprocess
import sys

SKILLS = {"gradients": r"gradient", "prediction errors": r"\berrors?\b|residual", "classification": r"classif", "statistics": r"statistic|\bstats\b|\bmean\b"}
HELP = ("I train a small coding model on your computer, then test whether it learned.\n\n"
        "Try:\n\u2022 Show my results\n\u2022 Show the answers\n\u2022 Teach it gradients\n\u2022 Plan a lesson on statistics\n\u2022 Show past runs\n\u2022 Paste some Python or C++ and I'll check it\n\n"
        "I can teach four skills so far: gradients, prediction errors, classification and statistics.")
NEED_MODELS = "I need both model files first. Choose them here, or drop them anywhere on this window."
QUESTION = re.compile(r"^(how|what|why|who|when|where|which|can|could|does|do|is|are|should|explain|tell me)\b", re.I)


def find_code(text):
    """Return (code, language) if the message carries code, else None."""
    fenced = re.search(r"```([\w+#]*)[^\S\n]*\n(.*?)(?:```|$)", text, re.S)
    if fenced: code, name = fenced[2], fenced[1].lower()
    else:
        code, name = re.sub(r"^\s*(please\s+)?(check|review|look at)\b[^\n]*:\s*\n", "", text, flags=re.I), ""
        if "#include" in code or re.search(r"^\s*(int|void|double|auto|template|class|struct)\b.*[({]", code, re.M) and ";" in code: name = "cpp"
        elif not re.search(r"^\s*(def|class|import|from|for|while|if|return|async def)\b.*[:\w]", code, re.M) and not re.search(r"^\w+\s*=[^=]", code, re.M): return None
        else:
            try: ast.parse(code)
            except (SyntaxError, ValueError, RecursionError):
                if not re.search(r"^\s*(def|class)\s+\w+.*:", code, re.M): return None
    if not code.strip(): return None
    return code, "cpp" if name in {"cpp", "c++", "cc", "cxx", "c"} else "python"


def intent(text):
    if find_code(text): return "code"
    low = text.lower().strip(" .!?")
    if re.fullmatch(r"(please )?(stop|cancel|abort)( (it|that|this|the (run|training)|training))?", low): return "stop"
    if re.search(r"\b(status|progress)\b|how('s| is) (it|the (run|training)) going|\bis it done\b", low): return "status"
    if re.search(r"\b(past|previous|saved|old|my|list|all) runs\b|\bhistory\b", low): return "runs"
    if re.search(r"\b(model files?|choose models?|set ?up|connect (the )?models?)\b", low): return "models"
    if re.search(r"^(show|see|give|view|open)\b.*\banswers?\b|^answers$", low): return "answers"
    if re.search(r"\b(results?|scores?|benchmark)\b|did it (learn|work|improve)|before and after", low): return "results"
    if re.fullmatch(r"(hi|hey|hello|yo|help|start|merry christmas|happy holidays)( there| athena)?|what can (you|it|athena) (do|teach).*|how does (this|it|athena) work", low): return "help"
    if re.fullmatch(r"check (my |some |this )?code", low): return "ask_code"
    if not QUESTION.search(low) or re.match(r"(can|could) you (please )?(teach|train|improve|plan)\b", low):
        if re.search(r"\bplan\b", low): return "plan"
        if re.search(r"\b(teach|train|improve|practi[cs]e|learn|get better)\b", low): return "train"
    return "open"


def about_code(report):
    lines = []
    for item in report["findings"][:8]:
        lines.append(f"\u2022 Line {item['range']['start_line']}: {item['message']}.")
    for claim in report["complexity_claims"]:
        if claim["resource"] == "time" and claim["expression"] != "unknown": lines.append(f"\u2022 {claim['scope']}: worst-case time looks like O({claim['expression']}).")
    if report["status"] != "completed": head = "I couldn't fully read that code. Check that it's complete."
    elif report["findings"]: head = f"I found {len(report['findings'])} thing{'s' if len(report['findings']) != 1 else ''} to look at:"
    else: head = "I didn't find any known problems."
    return "\n".join([head, *lines, "", "I read the code but didn't run it, so I can't promise it's correct."])


class Teacher:
    """Keep one local model process open between messages."""
    def __init__(self, path): self.path, self.process = path, None

    def command(self): return [sys.executable, "-m", "training_lab.chat", self.path]

    def ask(self, messages, cwd):
        if self.process is None or self.process.poll() is not None:
            self.process = subprocess.Popen(self.command(), cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            self.process.stdin.write(json.dumps(messages).encode()+b"\n"); self.process.stdin.flush()
            line = self.process.stdout.readline()
        except OSError: line = b""
        if not line: self.close(); raise ValueError("TEACHER_COULD_NOT_START")
        reply = json.loads(line)
        if "error" in reply: self.close(); raise ValueError(reply["error"])
        return reply["text"]

    def close(self):
        if self.process is None: return
        if self.process.poll() is None:
            self.process.terminate()
            try: self.process.wait(timeout=5)
            except subprocess.TimeoutExpired: self.process.kill(); self.process.wait()
        self.process.stdin.close(); self.process.stdout.close(); self.process = None


def system_prompt(results):
    rows = "; ".join(f"{name.replace('_', ' ')}: {row['tasks_solved']}/{row['tasks_total']}" for name, row in results["scores"].items())
    return ("You are the teacher model inside ATHENA, an app that trains a small coding model on the user's own computer. Answer briefly in plain text. "
            "You cannot start training, run code or open files yourself. To train, the user types a request such as 'Teach it gradients' and presses a button. "
            "Supported skills: gradients, prediction errors, classification, statistics. If you don't know something, say so. "
            f"Recorded test tasks solved: {rows}. This was one small trial and does not show that ATHENA beats plain training.")


def model_turns(messages, limit=6000):
    """Return the recent questions the teacher itself answered, kept short enough for its context window."""
    turns = []
    for asked, answered in reversed(list(zip(messages, messages[1:]))):
        if asked["role"] != "user" or answered.get("from") != "model": continue
        limit -= len(asked["text"])+len(answered["text"])
        if limit < 0 or len(turns) == 6: break
        turns = [{"role": m["role"], "content": m["text"]} for m in (asked, answered)]+turns
    return turns


class Chat:
    def __init__(self, bridge): self.bridge, self.teacher = bridge, None

    def close(self):
        if self.teacher: self.teacher.close()

    def reply(self, message, messages=()):
        kind, bridge = intent(message), self.bridge
        ready = bool(bridge.teacher and bridge.student)
        if kind == "help": return {"text": HELP}
        if kind == "ask_code": return {"text": "Paste it here and send it. I'll read it without running it."}
        if kind == "code":
            code, language = find_code(message)
            return {"text": about_code(bridge.check_code(code, language)["report"])}
        if kind == "results":
            data = bridge.recorded_results()
            return {"text": "Here's the recorded run. The student is a 0.5B coding model, tested on 12 tasks.", "card": "results", "scores": data["scores"],
                    "note": "One small trial. ATHENA's lead over plain training is too small to call."}
        if kind == "answers":
            stages = bridge.recorded_tasks()["stages"]
            rows = [(old, new) for old, new in zip(stages["before_training"], stages["athena_round_two"]) if new["passed"]]
            return {"text": "These are the tasks it solves after training. It solved none of them before.",
                    "code": "\n\n".join(f"{new['task']}\n  {new['answer'].strip()}" for _, new in rows)}
        if kind == "models": return {"text": "Both model files are connected." if ready else NEED_MODELS, "card": "models"}
        if kind == "runs":
            rows = bridge.list_runs()["runs"][:8]
            if not rows: return {"text": "No runs yet. Try \u201cTeach it gradients\u201d."}
            return {"text": "Your latest runs:\n"+"\n".join(f"\u2022 {r['run_id'][6:8]}/{r['run_id'][4:6]} {r['run_id'][9:11]}:{r['run_id'][11:13]}, {r['state']}: {r['goal']}" for r in rows)}
        if kind in {"status", "stop"}:
            if not bridge.active: return {"text": "Nothing is running right now."}
            if kind == "stop" and bridge.busy(): return {"text": "Stopped. Anything it already saved is still there.", "run": bridge.stop_run(bridge.active)}
            return {"text": "It's still running." if bridge.busy() else "Nothing is running. Here's the last run.", "card": "run", "run": bridge.run_status(bridge.active)}
        if kind in {"plan", "train"}:
            if bridge.busy(): return {"text": "One run is already going. Say \u201cstop\u201d to end it, or wait for it to finish."}
            if not ready: return {"text": NEED_MODELS, "card": "models"}
            goal = message.strip()[:512]
            if kind == "train":
                skills = [name for name, pattern in SKILLS.items() if re.search(pattern, message, re.I)]
                focus = " and ".join(skills) if skills else "whatever the teacher picks from its scores"
                return {"text": f"I'll test the student, teach it {focus}, then test it again. This trains a new copy of its last layer. Your original model file isn't changed.",
                        "card": "confirm", "goal": goal}
            self.close()
            return {"text": "I'm testing the student and choosing a lesson. This doesn't train anything.", "card": "run", "run": bridge.run_status(bridge.plan_training(goal)["run_id"])}
        if bridge.busy(): return {"text": "The models are busy with a run, so I can't answer open questions until it finishes. You can still ask for \u201cstatus\u201d or say \u201cstop\u201d."}
        if not bridge.teacher: return {"text": "I need the teacher model file to answer that. Without it I can still show results and check code.", "card": "models"}
        return self.ask(message, messages)

    def ask(self, message, messages):
        from .mcp_bridge import ROOT
        if len(message) > 4000: return {"text": "That's too long for the local model. Please keep it under 4,000 characters."}
        if self.teacher is None: self.teacher = Teacher(self.bridge.teacher)
        turns = [*model_turns(messages), {"role": "user", "content": message}]
        try: text = self.teacher.ask([{"role": "system", "content": system_prompt(self.bridge.recorded_results())}, *turns], ROOT)
        except ValueError as error:
            reason = {"WRONG_BASE_MODEL": "That teacher file isn't the one ATHENA was built for. Choose the 7B file named in the README.",
                      "PACKAGES_MISSING": "The model packages aren't installed yet. Step 3 of the README has the install command."}
            return {"text": reason.get(str(error), "The local teacher couldn't answer. Check that this computer has enough free memory.")}
        return {"text": text, "from": "model"}


def worker(path):
    """Load the verified teacher once, then answer one JSON line per request."""
    import hashlib
    def fail(code): print(json.dumps({"error": code}), flush=True); return 1
    first = sys.stdin.readline()
    try:
        from llama_cpp import Llama
        from teacher_model.teacher import SHA
    except ImportError: return fail("PACKAGES_MISSING")
    with open(path, "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA: return fail("WRONG_BASE_MODEL")
    model = Llama(model_path=path, n_ctx=4096, verbose=False)
    line = first
    while line:
        try: print(json.dumps({"text": model.create_chat_completion(json.loads(line), max_tokens=400, temperature=0.2)["choices"][0]["message"]["content"].strip()}), flush=True)
        except Exception: return fail("TEACHER_FAILED")
        line = sys.stdin.readline()
    return 0


if __name__ == "__main__": raise SystemExit(worker(sys.argv[1]))
