"""Tools for ATHENA's training agent. None of them can train, delete, run commands, open chosen paths or use the network."""
import ast
import datetime
import difflib
import functools
import hashlib
import importlib.util
import json
import math
import operator
import os
from pathlib import Path
import random
import re
import shutil
import tempfile
import threading
import time
from .formatting import unfence
from .integrations import enable_local_modules

enable_local_modules()
ROOT = Path(__file__).resolve().parents[1]
STAGES = ("before_training", "athena_round_one", "athena_round_two", "plain_round_one", "plain_round_two")
SKILLS = ("gradients", "errors", "classification", "statistics")
SECONDS, CHECKS, MAX_NOTES, NOTE_LENGTH = 6.0, 4096, 50, 300


def spec(name, description, properties=None, required=(), read_only=True):
    return {"name": name, "description": description, "annotations": {"readOnlyHint": read_only},
            "inputSchema": {"type": "object", "properties": properties or {}, "required": list(required), "additionalProperties": False}}


def text(limit, description): return {"type": "string", "minLength": 1, "maxLength": limit, "description": description}
def stage(description): return {"type": "string", "enum": list(STAGES), "description": description}


TASK = text(120, "Name of a test task, or a few words from it.")
SPECS = [
    spec("find_weak_spots", "Rank the student's skills by failed test tasks and list the near misses. Uses the recorded run, or a saved run if run_id is given.",
         {"stage": stage("Which round to look at. Default: the newest ATHENA round."), "run_id": text(22, "ID of a saved run.")}),
    spec("compare_rounds", "List the test tasks gained, lost and kept between two recorded rounds.", {"first": stage("Earlier round."), "second": stage("Later round.")}, ("first", "second")),
    spec("look_at_task", "Show the student's answer to one test task in every recorded round.", {"task": TASK}, ("task",)),
    spec("test_answer", "Check a Python expression on a test task's 4,096 checks. Inputs: x targets, p predictions, g gradients.",
         {"task": TASK, "expression": text(512, "One Python expression, such as max(p)-min(p).")}, ("task", "expression")),
    spec("lesson_preview", "Show sample practice exercises for one skill. They are separate from the test tasks.",
         {"skill": {"type": "string", "enum": list(SKILLS)}}, ("skill",)),
    spec("check_device", "Check this computer's memory, disk, model packages and model files, and whether a run should fit."),
    spec("run_history", "Compare the scores of saved runs on this computer, newest first."),
    spec("read_notes", "Read the agent's notebook of earlier findings."),
    spec("save_note", "Save one short finding to the notebook on this computer.", {"text": text(NOTE_LENGTH, "The finding, in one or two sentences.")}, ("text",), False),
]
LABELS = {"find_weak_spots": "Looked for weak spots", "compare_rounds": "Compared two rounds", "look_at_task": "Looked at a test task", "test_answer": "Tested an answer",
          "lesson_preview": "Looked at practice exercises", "check_device": "Checked this computer", "run_history": "Compared past runs", "read_notes": "Read its notes", "save_note": "Saved a note"}


def borrow(file, names, scope):
    """Take trusted definitions from the model code without importing it: those modules load numpy and the model runtime."""
    tree = ast.parse((ROOT/"teacher_model"/file).read_text(encoding="utf8"))
    keep = [node for node in tree.body if getattr(node, "name", None) in names or isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in node.targets)]
    exec(compile(ast.Module(keep, []), file, "exec"), scope)
    if missing := set(names)-set(scope): raise ValueError("SCORING_CODE_CHANGED:"+",".join(sorted(missing)))
    return scope


@functools.cache
def scoring():
    from codejudge import AnalysisRequest, SourceUnit, analyze
    scope = {"ast": ast, "math": math, "operator": operator, "random": random, "hashlib": hashlib, "unfence": unfence,
             "AnalysisRequest": AnalysisRequest, "SourceUnit": SourceUnit, "analyze": analyze}
    borrow("skills/repair.py", ("judge",), scope)
    borrow("skills/check.py", ("OPS", "CALLS", "number", "interpret"), scope)
    borrow("skills/trial.py", ("NEW", "answers"), scope)
    return borrow("skills/select_answer.py", ("parse", "matches", "testdata"), scope)


@functools.cache
def practice(): return borrow("harness/student.py", ("group",), borrow("skills/curriculum.py", ("TRAIN",), {}))


NODES = (ast.Expression, ast.Constant, ast.Name, ast.Load, ast.Store, ast.UnaryOp, ast.USub, ast.BinOp, ast.Compare, ast.Call, ast.Subscript, ast.Slice,
         ast.ListComp, ast.GeneratorExp, ast.comprehension, ast.Tuple, ast.operator, ast.cmpop)
ARGUMENTS = {"sum": (1, 1), "len": (1, 1), "abs": (1, 1), "int": (1, 1), "sorted": (1, 1), "list": (1, 1), "max": (1, 4), "min": (1, 4), "zip": (1, 3)}


def safe_expression(expression):
    """Only arithmetic over the three inputs. The interpreter that follows never calls eval."""
    try: tree = ast.parse(unfence(expression).strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError): raise ValueError("NOT_ONE_PYTHON_EXPRESSION") from None
    for node in ast.walk(tree):
        if not isinstance(node, NODES): raise ValueError("EXPRESSION_NOT_ALLOWED")
        if isinstance(node, ast.Constant) and type(node.value) not in (int, float, bool): raise ValueError("EXPRESSION_NOT_ALLOWED")
        if isinstance(node, ast.Name) and node.id.startswith("_"): raise ValueError("EXPRESSION_NOT_ALLOWED")
        if isinstance(node, ast.Call):
            # One-argument sum keeps lists from growing: sum(lists, start) would join them outside the step budget.
            low, high = ARGUMENTS.get(getattr(node.func, "id", None), (1, 0))
            if node.keywords or not low <= len(node.args) <= high: raise ValueError("EXPRESSION_NOT_ALLOWED")
    try: return scoring()["parse"](expression)
    except (ValueError, SyntaxError, RecursionError): raise ValueError("EXPRESSION_REJECTED") from None


def short(value, limit):
    value = " ".join(value.split())
    return (value, False) if len(value) <= limit else (value[:limit-1].rstrip()+"\u2026", True)


def memory_and_disk(folder):
    from .preflight import memory_snapshot
    memory = memory_snapshot()
    return memory.get("total_bytes"), memory.get("available_bytes"), shutil.disk_usage(folder).free


def gigabytes(value): return round(value/1e9, 1) if value else None


class Toolbox:
    def __init__(self, bridge, notes=None):
        self.bridge, self.notes, self.lock = bridge, Path(notes or ROOT/".athena/notes.json"), threading.Lock()

    def call(self, name, arguments):
        found = next((s for s in SPECS if s["name"] == name), None)
        if found is None: raise ValueError("UNKNOWN_TOOL")
        schema = found["inputSchema"]
        if not isinstance(arguments, dict) or set(arguments)-set(schema["properties"]) or set(schema["required"])-set(arguments): raise ValueError("INVALID_ARGUMENTS")
        for key, value in arguments.items():
            rule = schema["properties"][key]
            if not isinstance(value, str) or not value.strip() or len(value) > rule.get("maxLength", 64) or value not in rule.get("enum", [value]): raise ValueError("INVALID_ARGUMENTS")
        return getattr(self, name)(**arguments)

    def rows(self, stage): return self.bridge.recorded_tasks()["stages"][stage]

    def task_index(self, task):
        names = [row["task"] for row in self.rows("before_training")]
        wanted, best = set(re.findall(r"\w+", task.lower())), []
        for i, name in enumerate(names):
            words = set(re.findall(r"\w+", name.lower()))
            overlap = len(wanted & words)/max(1, len(wanted | words))
            ratio = difflib.SequenceMatcher(None, task.lower().strip(), name.lower()).ratio()
            # Letters alone can match by chance, so without a shared word the spelling must be close.
            best.append((max(overlap, ratio) if wanted & words or ratio > .75 else 0, i))
        score, index = max(best, key=lambda pair: (pair[0], -pair[1]))
        if score < .45: raise ValueError("TASK_NOT_FOUND")
        return index

    def run_rows(self, run_id, stage):
        """Per-task answers of a saved run. run_status checks the ID, so it can't become another path."""
        self.bridge.run_status(run_id)
        from .mcp_bridge import BRANCHES
        files = {name: self.bridge.runs/run_id/(key+".json") for key, name in BRANCHES.items()}
        for name in (stage,) if stage else ("athena_round_two", "athena_round_one", "before_training"):
            rows = self.bridge.saved(files[name])
            if isinstance(rows, list) and rows: return name, rows
        raise ValueError("RUN_HAS_NO_TEST_ANSWERS")

    def find_weak_spots(self, stage=None, run_id=None):
        if run_id: name, rows = self.run_rows(run_id, stage)
        else: name = stage or "athena_round_two"; rows = self.rows(name)
        skills = {}
        for row in rows:
            entry = skills.setdefault(row["skill"], {"skill": row["skill"], "failed": 0, "total": 0})
            entry["total"] += 1; entry["failed"] += not row["passed"]
        ranked = sorted(skills.values(), key=lambda e: (-e["failed"]/e["total"], -e["failed"], e["skill"]))
        close = sorted((row for row in rows if not row["passed"] and row["correct"]), key=lambda row: -row["correct"])[:3]
        return {"source": run_id or "recorded run", "stage": name, "tasks_solved": sum(row["passed"] for row in rows), "tasks_total": len(rows), "weakest_first": ranked,
                "near_misses": [{"task": short(row["task"], 70)[0], "percent_correct": round(100*row["correct"]/CHECKS, 1), "answer": short(row["answer"], 90)[0]} for row in close]}

    def compare_rounds(self, first, second):
        before, after = self.rows(first), self.rows(second)
        result = {"first": first, "second": second, "gained": [], "lost": [], "still_solved": [], "still_failing": 0}
        for old, new in zip(before, after):
            if new["passed"] and not old["passed"]: result["gained"].append(new["task"])
            elif old["passed"] and not new["passed"]: result["lost"].append(new["task"])
            elif new["passed"]: result["still_solved"].append(new["task"])
            else: result["still_failing"] += 1
        return result

    def look_at_task(self, task):
        index, cut, answers = self.task_index(task), False, []
        for name in STAGES:
            row = self.rows(name)[index]
            answer, was_cut = short(row["answer"], 130); cut = cut or was_cut
            answers.append({"stage": name, "answer": answer, "correct": row["correct"], "passed": row["passed"]})
        result = {"task": row["task"], "skill": row["skill"], "checks": CHECKS, "answers": answers}
        return dict(result, cut=True) if cut else result

    def test_answer(self, task, expression):
        index, tree, kit = self.task_index(task), safe_expression(expression), scoring()
        name, deadline, correct, done, miss = self.rows("before_training")[index]["task"], time.monotonic()+SECONDS, 0, 0, None
        if kit["NEW"][index] != name: raise ValueError("SCORING_CODE_CHANGED")
        for row in kit["testdata"]():
            if time.monotonic() > deadline: raise ValueError("ANSWER_TOO_SLOW")
            wanted = kit["answers"](*row)[index]
            done += 1
            if kit["matches"](tree, row, wanted): correct += 1
            elif miss is None or len(row[0]) < len(miss[0][0]): miss = (row, wanted)
        result = {"task": name, "correct": correct, "checks": done, "passed": correct == done == CHECKS}
        if miss:
            (x, p, g), wanted = miss
            result["smallest_failed_check"] = {"x": x[:5], "p": p[:5], "g": g[:5], "expected": wanted[:5] if isinstance(wanted, list) else wanted}
            if len(x) > 5: result["cut"] = True
        return result

    def lesson_preview(self, skill):
        kit = practice()
        exercises = [pair for i, pair in enumerate(kit["TRAIN"]) if kit["group"](i) == skill]
        return {"skill": skill, "exercise_kinds": len(exercises), "samples": [{"exercise": title, "answer": answer} for title, answer in exercises[:5]],
                "note": "Practice material only. None of these is a test task."}

    def check_device(self):
        total, free, disk = memory_and_disk(ROOT)
        packages = {name: importlib.util.find_spec(name) is not None for name in ("numpy", "gguf", "llama_cpp")}
        paths = {"teacher": self.bridge.teacher, "student": self.bridge.student}
        sizes = [Path(p).stat().st_size for p in paths.values() if p and Path(p).is_file()]
        # A rule of thumb: the largest model file, a fifth more for working space, and 2 GB for everything else.
        need = max(sizes)*1.2+2e9 if self.bridge.teacher and sizes else None
        problems = [f"{name} model file is not connected" for name, path in paths.items() if not path]
        problems += ["missing packages: "+", ".join(name for name, there in packages.items() if not there)] if not all(packages.values()) else []
        if need and total and need > total: problems.append("not enough memory for the larger model")
        if disk < 2e9: problems.append("less than 2 GB of free disk space")
        verdict = "Not ready: "+"; ".join(problems)+"." if problems else "Can't measure memory, so I can't say if a run fits." if not total else "A run should fit. This is an estimate."
        if problems == ["student model file is not connected"]: verdict = "Open questions should work. Planning and training also need the student model file."
        return {"processor_threads": os.cpu_count(), "memory_gb": gigabytes(total), "memory_free_gb": gigabytes(free), "disk_free_gb": gigabytes(disk),
                "packages": packages, "model_files": {name: bool(path) for name, path in paths.items()}, "memory_needed_gb": gigabytes(need), "ready": not problems and bool(total), "verdict": verdict}

    def run_history(self):
        rows, listed = [], self.bridge.list_runs()["runs"]
        for run in listed[:4]:
            status = self.bridge.run_status(run["run_id"])
            rows.append({"run_id": run["run_id"], "state": status["state"], "training": status["training"], "goal": short(status["goal"], 60)[0],
                         "solved": {name: f"{score['tasks_solved']}/{score['tasks_total']}" for name, score in status["scores"].items()}})
        result = {"runs": rows, "recorded_run": {name: f"{score['tasks_solved']}/{score['tasks_total']}" for name, score in self.bridge.recorded_results()["scores"].items()}}
        return dict(result, cut=True) if len(listed) > 4 else result

    def load_notes(self):
        try: saved = json.loads(self.notes.read_text(encoding="utf8"))
        except (OSError, ValueError): return []
        if not isinstance(saved, list): return []
        return [{"date": n["date"][:10], "text": n["text"][:NOTE_LENGTH]} for n in saved if isinstance(n, dict) and isinstance(n.get("date"), str) and isinstance(n.get("text"), str)][-MAX_NOTES:]

    def read_notes(self):
        notes, shown, size = self.load_notes(), [], 0
        for note in reversed(notes):
            size += len(note["text"])+40
            if size > 1300: break
            shown.append(note)
        return {"notes": shown, "saved": len(notes), **({"cut": True} if len(shown) < len(notes) else {})}

    def save_note(self, text):
        with self.lock:
            notes = [n for n in self.load_notes() if n["text"] != " ".join(text.split())]
            notes = [*notes, {"date": datetime.date.today().isoformat(), "text": " ".join(text.split())}][-MAX_NOTES:]
            self.notes.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            handle, name = tempfile.mkstemp(dir=self.notes.parent, suffix=".tmp")
            try:
                with os.fdopen(handle, "w", encoding="utf8") as file: json.dump(notes, file)
                os.replace(name, self.notes)
            except BaseException:
                Path(name).unlink(missing_ok=True); raise
        return {"saved": True, "notes": len(notes)}
