"""One trusted worker per job, serialized by the supervisor. JSON-only output."""
import json
import os
from pathlib import Path
import sys
import threading
import time
from .contracts import read, canonical, digest
from .runtime import train, generator, environment
from .storage import atomic


def evaluate(job, boundary):
    from codejudge.contracts import SourceUnit, AnalysisRequest
    from codejudge.orchestration import analyze
    from codejudge.judging import ProblemSpec, judge
    from .isolation import DockerRunner
    import hashlib
    runner = DockerRunner(job.get("image"), job.get("namespace"))
    if not runner.probe().available: raise ValueError("ISOLATION_UNAVAILABLE")
    evaluation = read(job["evaluation"])
    if digest(evaluation) != job["evaluation_hash"]: raise ValueError("EVALUATION_CHANGED")
    generate = generator(job)
    tasks = evaluation["tasks"]
    results = []
    for task in tasks:
        if not boundary(): raise ValueError("CANCELLED")
        code = generate(task["prompt"])
        source = SourceUnit("student.py", "python", hashlib.sha256(code.encode()).hexdigest(), "utf-8", code)
        report = judge(source, ProblemSpec.from_dict(task["problem"]), analyze(AnalysisRequest(source)), authorized=True, runner=runner)
        verdicts = [r.run.verdict for r in report.test_results]
        valid = bool(verdicts) and not any(v in {"inconclusive", "infrastructure_error"} for v in verdicts)
        row = {"task_id": task["id"], "skill_ids": task["skill_ids"], "valid": valid,
               "passed": all(v == "accepted" for v in verdicts) if valid else None, "code": code,
               "report": report.to_dict(), "complexity_status": "unproven"}
        results.append(row)
    valid = [r for r in results if r["valid"]]
    per_skill = []
    for skill in sorted({s for r in results for s in r["skill_ids"]}):
        rows = [r for r in results if skill in r["skill_ids"]]
        measured = [r for r in rows if r["valid"]]
        passing = sum(r["passed"] for r in measured)
        per_skill.append({"skill_id": skill, "evaluated": len(rows), "valid": len(measured), "passing": passing,
                          "success_fraction": passing/len(measured) if measured else None,
                          "uncertainty": "Finite development sample; no generalization established."})
    return {"tasks": results, "metrics": {"evaluated": len(results), "valid": len(valid),
            "passing": sum(r["passed"] for r in valid), "pass_at_1": sum(r["passed"] for r in valid)/len(valid) if valid else None,
            "per_skill": per_skill,
            "fixture": job["config"]["mode"] == "fixture"}}


def main():
    job = read(sys.argv[1]); progress = Path(job["progress"])
    def emit(kind, payload):
        with progress.open("a") as stream: stream.write(canonical({"type": kind, "payload": payload})+"\n"); stream.flush()
    paused = False
    def boundary():
        nonlocal paused
        while True:
            action = read(job["control"])["action"]
            if action == "cancel": return False
            if action != "pause":
                if paused: emit("worker_resumed", {}); paused = False
                return True
            if not paused: emit("worker_paused", {}); paused = True
            time.sleep(0.05)
    try:
        if job["operation"] == "environment": result = environment()
        elif job["operation"] == "teacher":
            from .teacher import propose
            result = propose(job)
        elif job["operation"] == "train": result = train(job, emit, boundary)
        elif job["operation"] == "evaluate": result = evaluate(job, boundary)
        elif job["operation"] == "reload":
            generate = generator(job)
            sample = generate("print", max_new_tokens=2)
            result = {"reload_verified": isinstance(sample, str)}
        else: raise ValueError("UNSUPPORTED_WORKER_JOB")
        atomic(job["result"], {"ok": True, "result": result})
    except Exception as error:
        code = str(error) if isinstance(error, ValueError) and str(error).isupper() and len(str(error)) < 128 else "WORKER_FAILED_"+type(error).__name__.upper()
        # Do not log dependency exception messages, model content or environment values.
        atomic(job["result"], {"ok": False, "error": code})
        return 1
    return 0


if __name__ == "__main__": raise SystemExit(main())
