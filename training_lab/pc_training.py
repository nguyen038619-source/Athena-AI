"""Resumable owner-approved training session for the target PC.

Runs the existing supervisor steps in order and writes one results page. Every
gate stays in place: approvals are hash-bound and recorded, and the sealed test
is used once per checkpoint. Nothing is downloaded and nothing is faked.
"""
import importlib.util
from pathlib import Path
import sys
import time
import uuid
from .contracts import read
from .storage import atomic, now

CONFIGS = Path(__file__).resolve().parent/"configs"
FAILED = {"FAILED", "BUDGET_EXCEEDED", "CANCELLED"}
RUNS = (("student_athena", "student-athena"), ("student_control", "student-control"))
NAMES = {"student_athena": "Student, ATHENA-directed", "student_rules": "Student, data-scientist rules", "student_control": "Student, fixed plan"}
IDLE_SECONDS = 30  # A step that stops without a final state is an error, not something to wait for.


def say(text): print("["+time.strftime("%H:%M:%S")+"] "+text, file=sys.stderr, flush=True)


def open_lab(workspace, image):
    from .supervisor import Supervisor
    root = Path(workspace).resolve()
    for name in ("models", "data", "evaluation", "state"): (root/name).mkdir(parents=True, exist_ok=True)
    return Supervisor(root/"state", root/"models", root/"data", root/"evaluation", image=image)


def close_lab(lab): lab.close(); lab.store.db.close()


def judge_works(image):
    """One harmless program through the same mounted path real judging uses."""
    from codejudge.contracts import SourceUnit
    from codejudge.judging import Limits
    from .isolation import DockerRunner
    import hashlib
    code = "print(int(input())*2)\n"; runner = DockerRunner(image, "pc-check")
    if not runner.probe().available: return False
    folder, _ = runner.prepare(SourceUnit("check.py", "python", hashlib.sha256(code.encode()).hexdigest(), "utf-8", code), Limits())
    try: found = runner.run(folder, b"21\n", Limits())
    finally: runner.cleanup(folder)
    return found.result.verdict == "accepted" and found.stdout.strip() == b"42"


def blockers(lab):
    from .preflight import inspect_environment
    report = inspect_environment(lab.store.root, image=lab.image); found = []
    missing = [name for name, version in report["runtime"]["dependencies"].items() if not version]
    if importlib.util.find_spec("accelerate") is None: missing.append("accelerate")
    if missing: found.append("Python packages missing: "+", ".join(missing))
    if not report["runtime"]["cuda"]: found.append("PyTorch cannot see the NVIDIA GPU")
    if not report["isolation"]["available"]: found.append("Docker judge unavailable: "+str(report["isolation"]["reason"]))
    elif not judge_works(lab.image): found.append("Docker judge starts but cannot run a mounted program: check Docker Desktop WSL integration")
    for role in ("controller", "student"):
        body = read(CONFIGS/("register-"+role+".json")); path = lab.model_root/body["path"]
        if not (path/"config.json").is_file() or not list(path.glob("*.safetensors")): found.append("Model files missing: "+str(path))
        elif not (path/"PROVENANCE.txt").is_file(): found.append("Write the source URL and exact revision into "+str(path/"PROVENANCE.txt"))
    if report["storage"]["free_bytes"] < 10*1024**3: found.append("Less than 10 GB of free disk space")
    return found, report


def summary(report):
    return {"gpu": report["runtime"]["device"], "gpu_memory": report["gpu_memory"], "packages": report["runtime"]["dependencies"],
            "system_memory": report["system_memory"], "isolation": report["isolation"]["available"]}


def check(workspace, image):
    from .service import OwnerLock
    lock = OwnerLock(Path(workspace).resolve()/"state")
    try:
        lab = open_lab(workspace, image)
        try: found, report = blockers(lab)
        finally: close_lab(lab)
    finally: lock.close()
    return {"status": "blocked" if found else "ready", "blockers": found, "machine": summary(report), "training_started": False}


class Session:
    def __init__(self, lab, root, *, configs=CONFIGS, poll=.5):
        self.lab, self.root, self.configs, self.poll = lab, Path(root).resolve(), Path(configs), poll
        self.path = self.root/"state/pc_training.json"
        self.state = read(self.path) if self.path.exists() else {"started_at": now(), "notes": []}
        self.pipeline = lab.pipeline()

    def save(self, **changes): self.state.update(changes); atomic(self.path, self.state)

    def note(self, text):
        say(text)
        if text not in self.state["notes"]: self.save(notes=self.state["notes"]+[text])

    def config(self, name): return read(self.configs/(name+".json"))

    def wait(self, probe, done):
        shown = idle = None
        while True:
            value = probe()
            if value["state"] != shown: shown = value["state"]; say("  "+shown)
            if value["state"] in done | FAILED and not self.lab.active: return value
            if self.lab.active: idle = None
            elif idle is None: idle = time.monotonic()
            elif time.monotonic()-idle > IDLE_SECONDS: raise ValueError("STEP_STOPPED_WITHOUT_RESULT")
            time.sleep(self.poll)

    def models(self):
        known = {m["model_id"] for m in self.lab.store.models()}
        for role in ("controller", "student"):
            body = self.config("register-"+role)
            if body["model_id"] in known: continue
            source = self.lab.model_root/body["path"]/"PROVENANCE.txt"
            if source.is_file(): body["provenance"] = source.read_text().strip()[:512]
            say("Registering "+body["model_id"]); self.lab.register(body)

    def data(self):
        body = self.config("data-prepare")
        folders = [root/body["name"] for root in (self.lab.data_root, self.lab.evaluation_root)]; path = folders[0]/"manifest.json"
        if self.state.get("data") and self.state.get("data_name") != body["name"]:
            # Runs stay in the store as history, but results must not mix two versions of the data.
            self.state = {k: v for k, v in self.state.items() if k in ("started_at", "notes")}
            self.note("The training data changed since the last session, so everything is trained again.")
        def trainable(): return path.exists() and all(read(path)[role]["export"] for role in ("controller", "student"))
        if not trainable():
            # An unfinished build is set aside, never deleted, so a rerun starts clean.
            for folder in folders:
                if folder.exists(): folder.rename(folder.with_name(folder.name+".unfinished-"+time.strftime("%Y%m%d%H%M%S")+"-"+uuid.uuid4().hex[:6]))
            say("Building datasets and checking every student answer in Docker"); self.pipeline.prepare_data(body)
        if not trainable():
            rows = read(folders[0]/"student/source.json")["records"]
            self.note("Student answers the judge did not accept: "+(", ".join(r["id"] for r in rows if r["split"] != "diagnostic" and not r["training_eligible"]) or "none; the text check failed"))
            raise ValueError("DATASET_NOT_TRAINABLE")
        manifest = read(path)
        self.save(data_name=body["name"], data={role: manifest[role]["export"]["records"] for role in ("controller", "student")})

    def study(self, key, name, evaluate):
        """One controller fine-tune. A finished study is reused, a failed one is replaced."""
        service = self.pipeline.controller(); done = "COMPLETE" if evaluate else "TRAINED_PENDING_EVALUATION"
        ident = self.state.get(key); status = service.status(ident) if ident else None
        if status and status["state"] == done: return status
        if not status or status["state"] != "TRAINED_PENDING_EVALUATION":
            say("Controller training: "+name)
            status = service.prepare(self.config(name)); ident = status["study_id"]; pinned = status["preparation_hash"]
            self.save(**{key: ident})
            self.pipeline.controller_action(ident, "approve", {"preparation_hash": pinned})
            self.pipeline.controller_action(ident, "start", {"preparation_hash": pinned, "execute": True})
            status = self.wait(lambda: service.status(ident), {"TRAINED_PENDING_EVALUATION"})
        if evaluate and status["state"] == "TRAINED_PENDING_EVALUATION":
            say("Scoring the controller before and after training")
            self.pipeline.controller_action(ident, "evaluate", {})
            status = self.wait(lambda: service.status(ident), {"COMPLETE"})
        if status["state"] != done: raise ValueError("CONTROLLER_"+str(status["error"]))
        return status

    def controller(self):
        self.study("smoke_id", "controller-smoke", False)
        status = self.study("study_id", "controller-study", True)
        if status["evaluation"]["delta"] < 0:
            self.note("The tuned controller scored worse than its base, so the base controller directed the student.")
            return self.config("controller-study")["controller_id"]
        planning = status["evaluation"].get("planning")
        if planning and planning["candidate_valid"] < planning["baseline_valid"]:
            self.note("The tuned controller wrote fewer usable plans than its base, so the base controller directed the student.")
            return self.config("controller-study")["controller_id"]
        if not status.get("promoted_model_id"):
            status = self.pipeline.controller_action(status["study_id"], "promote", {"adapter_fingerprint": status["checkpoint"]["adapter_fingerprint"]})
        return status["promoted_model_id"]

    def student(self, key, name, teacher=None, rules=False):
        ident = self.state.get(key); run = self.lab.store.get(ident) if ident else None
        if run and run["state"] == "COMPLETE": return run
        say("Student experiment: "+name)
        body = self.config(name)
        if teacher: body["teacher_id"] = teacher
        ident = self.lab.create(body)["run_id"]; self.save(**{key: ident})
        self.lab.command(ident, "start", {})
        run = self.wait(lambda: self.lab.store.get(ident), {"AWAITING_APPROVAL"})
        if run["state"] == "AWAITING_APPROVAL":
            if rules: self.lab.command(ident, "plan", {"plan": self.rules_plan(ident, run["plan"])})
            status = self.lab.status(ident); hp = status["plan"]["hyperparameters"]
            say("Plan approved within your limits: %d steps, learning rate %g, rank %d" % (hp["steps"], hp["learning_rate"], hp["rank"]))
            self.lab.command(ident, "approve", {"plan_id": status["plan"]["plan_id"], "plan_hash": status["plan_hash"]})
            run = self.wait(lambda: self.lab.store.get(ident), {"COMPLETE"})
        if run["state"] != "COMPLETE": self.note(name+" stopped: "+str(run["error"]))
        return run

    def rules_plan(self, ident, plan):
        from .data_science import limits, recommend
        choices = recommend(limits(plan), self.lab.analysis(ident)); hp = dict(plan["hyperparameters"], **{k: choices[k] for k in ("steps", "learning_rate", "rank")})
        return dict(plan, hyperparameters=hp, skill_ids=choices["skill_ids"], rationale="Data-scientist rules, not the controller. "+choices["rationale"])

    def run_of(self, key): return self.lab.store.get(self.state[key]) if self.state.get(key) else None

    def finished(self, key): return (self.run_of(key) or {}).get("state") == "COMPLETE"

    def arms(self): return (("student_rules" if self.state.get("student_rules") else "student_athena"), "student_control")

    def students(self, teacher):
        if not self.finished("student_rules"):
            run = self.student(*RUNS[0], teacher)
            if run["state"] == "COMPLETE": self.save(student_rules=None)
            elif run["error"] == "CONTROLLER_PLAN_INVALID":
                self.student("student_rules", RUNS[1][1], rules=True)
        if self.state.get("student_rules"):  # Repeated on every rerun, so the page never loses it.
            self.note("The controller could not write a usable plan. The data-scientist rules directed this student instead; it is not an ATHENA-directed result.")
        self.student(*RUNS[1])

    def tools(self, key):
        """Train the compiler network on the finished student and measure both together."""
        run = self.run_of(key)
        if not run or run["state"] != "COMPLETE" or (run.get("compiler_network") or {}).get("status") == "completed": return
        say("Compiler network: training and testing it with the student"); self.pipeline.compiler_network(run["run_id"])
        while self.lab.active: time.sleep(self.poll)
        receipt = self.run_of(key)["compiler_network"]
        if receipt["status"] != "completed": self.note("Compiler network not measured: "+receipt["error"])

    def judge_ready(self):
        from .isolation import DockerRunner
        return DockerRunner(self.lab.image).probe().available

    def final(self, key):
        run = self.run_of(key); ident = self.state.get(key)
        if not run or run["state"] != "COMPLETE" or run.get("final_evaluation"): return
        def adapter(value): return read(self.lab.store.path(value["run_id"], "candidate/checkpoint_manifest.json"))["adapter_fingerprint"]
        for other in self.arms():
            twin = self.run_of(other)
            if other != key and twin and twin.get("final_evaluation") and adapter(twin) == adapter(run):
                self.save(**{key+"_sealed_from": other}); self.note("Both students ended up identical, so they share one sealed test score."); return
        # The sealed test can be used once, so check the judge before spending it.
        if not self.judge_ready(): raise ValueError("ISOLATION_UNAVAILABLE")
        body = self.config("protected-register"); service = self.pipeline.protected()
        try: record = service.protocol(body["protocol_id"])[0]
        except ValueError as error:
            if str(error) != "PROTECTED_PROTOCOL_NOT_REGISTERED": raise
            record = service.register(body)
        say("Sealed final test: "+key)
        try:
            self.pipeline.final_evaluate(ident, {"protocol_id": body["protocol_id"], "expected_hash": record["hash"], "execute": True})
            while self.lab.active: time.sleep(self.poll)
        except ValueError as error: self.note("Sealed test not scored for "+key+": "+str(error)); return
        receipt = self.run_of(key)["final_evaluation"]
        if receipt["status"] != "completed": self.note("Sealed test failed for "+key+": "+str(receipt.get("error"))+". It is one-time, so it cannot be repeated.")

    def results(self, machine):
        service = self.pipeline.controller(); study = self.state.get("study_id")
        status = service.status(study) if study else None
        done = status is not None and status["state"] == "COMPLETE"
        value = {"created_at": now(), "machine": machine, "data": self.state.get("data"), "notes": self.state["notes"], "controller": None, "students": {}}
        if done:
            value["controller"] = {"study_id": study, "fixture": status["fixture"], "before": status["evaluation"]["baseline"]["metrics"],
                                   "after": status["evaluation"]["candidate"]["metrics"], "delta": status["evaluation"]["delta"], "planning": status["evaluation"].get("planning"), "directed_student": bool(status.get("promoted_model_id")),
                                   "steps": status["checkpoint"]["steps"], "seconds": status["checkpoint"]["elapsed_seconds"]}
        from .data_science import explain_curve, paired_test
        sealed = True
        for key in ("student_athena",)*bool(self.state.get("student_rules"))+self.arms():
            run = self.run_of(key); owner = self.run_of(self.state.get(key+"_sealed_from")) if self.state.get(key+"_sealed_from") else run
            comparison = (run or {}).get("comparison"); final = (owner or {}).get("final_evaluation"); metrics = (run or {}).get("metrics") or []
            ok = bool(run) and run["state"] == "COMPLETE" and bool(comparison) and comparison["comparable"] is True
            if key in self.arms(): done = done and ok; sealed = sealed and (final or {}).get("status") == "completed"
            value["students"][key] = {"run_id": self.state.get(key), "state": run["state"] if run else "NOT_RUN", "error": run["error"] if run else None,
                "measured": ok, "fixture": run["fixture"] if run else None,
                "before": comparison["baseline"] if comparison else None, "after": comparison["candidate"] if comparison else None,
                "delta": comparison["delta"] if comparison else None, "outcome": comparison["outcome"] if comparison else None,
                "steps": len(metrics), "tokens": metrics[-1]["tokens"] if metrics else 0,
                "training_seconds": sum(m["step_seconds"] for m in metrics),
                "peak_gpu_bytes": max((m["gpu_memory_bytes"] or 0 for m in metrics), default=0) or None,
                "sealed_test": {"status": final["status"], "metrics": final["metrics"], "error": final.get("error")} if final else None,
                "loss_curve": explain_curve(metrics) if metrics else None, "before_after": paired_test(comparison["paired_tasks"]) if ok else None,
                "compiler_network": (run or {}).get("compiler_network")}
        value["status"] = ("complete" if sealed else "complete_except_sealed_test") if done else "incomplete"
        folder = self.root/"results"; folder.mkdir(exist_ok=True)
        atomic(folder/"results.json", value); (folder/"RESULTS.md").write_text(render(value), encoding="utf-8")
        return dict(value, results_page=str(folder/"RESULTS.md"))


def render(value):
    def score(metrics, total): return "-" if not metrics else str(metrics["passing"])+" / "+str(metrics[total])
    lines = ["# ATHENA training results", "", "Status: **"+value["status"]+"**. "+value["created_at"], ""]
    if (value["controller"] or {}).get("fixture") or any(s["fixture"] for s in value["students"].values()):
        lines += ["**SYNTHETIC FIXTURE: not a real model result.**", ""]
    lines += ["| What | Before | After | Sealed test | Steps | Training time | Peak GPU |", "|---|---|---|---|---|---|---|"]
    c = value["controller"]
    if c: lines.append("| Controller (decision tasks) | %s | %s | - | %d | %.0f s | - |" % (score(c["before"], "attempted"), score(c["after"], "attempted"), c["steps"], c["seconds"]))
    p = (c or {}).get("planning")
    if p: lines.append("| Controller (usable training plans) | %d / %d | %d / %d | - | - | - | - |" % (p["baseline_valid"], p["attempted"], p["candidate_valid"], p["attempted"]))
    for key, s in value["students"].items():
        final = s["sealed_test"] or {}; sealed = "FAILED: "+str(final.get("error")) if final.get("status") == "failed" else score(final.get("metrics"), "valid")
        gpu = "%.1f GB" % (s["peak_gpu_bytes"]/1024**3) if s["peak_gpu_bytes"] else "-"
        lines.append("| %s | %s | %s | %s | %d | %.0f s | %s |" % (NAMES[key], score(s["before"], "valid"), score(s["after"], "valid"), sealed, s["steps"], s["training_seconds"], gpu))
        if s["state"] != "COMPLETE": lines.append("| %s: %s %s | | | | | | |" % (NAMES[key], s["state"], s["error"] or ""))
        tool = s.get("compiler_network") or {}
        if tool.get("status") == "completed": lines.append("| Same student without, then with, the compiler network | %s | %s | - | - | - | - |" % (score(tool["student_alone"], "valid"), score(tool["with_tool"], "valid")))
    lines += ["", "Scores are tasks passed out of tasks scored.", ""]+["- "+n for n in value["notes"]]
    lines += ["", "## Data scientist's reading", ""]
    for key, s in value["students"].items():
        if s.get("loss_curve"): lines.append("- "+NAMES[key]+": "+s["loss_curve"])
        t = s.get("before_after")
        if t: lines.append("- %s: %d tasks gained, %d lost. %s" % (NAMES[key], t["gained"], t["lost"], "The change is larger than chance usually gives." if t["clear_evidence"] else "This could be chance."))
        tool = s.get("compiler_network") or {}
        if tool.get("status") == "completed":
            lines.append("- Compiler network: right on %d of %d unseen practice drafts; the compiler alone was right on %d. %s It tried %d repairs and kept %d." % (tool["network_correct"], tool["validation_drafts"], tool["compiler_only_correct"],
                         "The network decided when to repair." if tool["decides"] == "network" else "The network was no better, so the compiler alone decided.", tool["repairs_tried"], tool["repairs_kept"]))
    lines += ["- The fixed plan always uses the maximum steps, learning rate and rank. ATHENA may only match or lower them, so it wins only if gentler training is better.",
              "- The two research branches do not run in this session, so these results say nothing about them."]
    lines += ["", "These test sets are tiny. A difference of one or two tasks is not evidence of general improvement.", ""]
    return "\n".join(lines)


def run(workspace, image, confirm):
    from .service import OwnerLock
    if confirm != "TRAIN":
        return {"status": "needs_owner_approval", "training_started": False,
                "approval_covers": "2-step controller smoke run, 45-step controller run, two student runs of up to 160 steps, a small compiler network, and one sealed test per student.",
                "limits": "At most 1 hour and 8 GB per run. Base models are never changed.", "to_approve": "add --confirm TRAIN"}
    root = Path(workspace).resolve(); lock = OwnerLock(root/"state")
    try:
        lab = open_lab(root, image)
        try:
            found, report = blockers(lab)
            if found: return {"status": "blocked", "blockers": found, "training_started": False}
            return execute(Session(lab, root), summary(report))
        finally: close_lab(lab)
    finally: lock.close()


def execute(session, machine):
    session.save(notes=[])  # Notes describe this attempt; earlier failures stay in the run records.
    error = None
    try:
        session.models(); session.data(); teacher = session.controller()
        session.students(teacher); session.tools(session.arms()[0])
        for key in session.arms(): session.final(key)
    except Exception as problem:  # Whatever went wrong, the owner still gets a results page saying so.
        error = str(problem) if isinstance(problem, ValueError) and str(problem).isupper() else "PC_TRAINING_STEP_FAILED_"+type(problem).__name__.upper()
        session.note("Stopped: "+error)
    return dict(session.results(machine), error=error)
