"""Local service launcher, fixture setup and authenticated gateway JSON client."""
import argparse
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import urllib.error
import urllib.request
from .contracts import read, canonical
from .storage import atomic


def fixture_init(root):
    root = Path(root).resolve()
    for name in ("models/fixture-student", "data", "evaluation", "state"): (root/name).mkdir(parents=True, exist_ok=True)
    paths = [root/"models/fixture-student/fixture.json", root/"data/owned.json", root/"evaluation/owned.json"]
    if any(p.exists() for p in paths): raise ValueError("FIXTURE_EXISTS_PRESERVED")
    atomic(paths[0], {"kind": "character-low-rank-fixture-v1", "alphabet": "\n"+"".join(chr(i) for i in range(32, 127))})
    def record(ident, split, prompt, answer):
        return {"id": ident, "family": ident, "split": split, "prompt": prompt, "answer": answer,
                "license": "owned", "source_revision": "athena-owned-fixture-v1", "verified": True,
                "training_eligible": True, "skill_ids": ["python_basics"]}
    atomic(paths[1], {"schema_version": "1.0.0", "records": [
        record("sum_training", "train", "Read two integers and print their sum.", "a,b=map(int,input().split());print(a+b)\n"),
        record("double_validation", "validation", "Read one integer and print twice its value.", "print(2*int(input()))\n")]})
    atomic(paths[2], {"schema_version": "1.0.0", "tasks": [{"id": "length_test", "family": "length_test",
        "prompt": "Read a line and print its character count.", "skill_ids": ["python_basics"], "license": "owned",
        "problem": {"schema_version": "1.0.0", "language": "python", "tests": [
            {"id": "empty", "input": "\n", "expected": "0\n"}, {"id": "hello", "input": "hello\n", "expected": "5\n"}]}}]})
    cfg = {"model_id": "fixture-student", "dataset": "owned.json", "evaluation": "owned.json", "mode": "scaffold",
           "objective": "Compare bounded training strategies for Python basics."}
    atomic(root/"scaffold.json", cfg)
    atomic(root/"fixture-run.json", dict(cfg, mode="fixture"))
    registration = {"model_id": "fixture-student", "path": "fixture-student", "license": "owned",
                    "provenance": "ATHENA owned synthetic character-model fixture v1", "backend": "fixture"}
    atomic(root/"register.json", registration)
    requirement = {"schema_version": "1.0.0", "requirement_id": "python-basics-v1", "objective": cfg["objective"],
                   "skill_ids": ["python_basics"], "evidence_ids": ["dataset_snapshot", "baseline_summary"],
                   "baseline_artifact": "baseline_summary", "evaluation_protocol": "static-v1", "hardware_snapshot_id": None, "fixture": True}
    research_budget = {"max_seconds": 10.0, "max_candidates": 2, "max_source_bytes": 4096,
                       "max_steps": 4, "max_tokens": 8192, "max_memory_bytes": 6442450944}
    def candidate(ident, origin, lr):
        external = origin == "external_research"
        return {"schema_version": "1.0.0", "candidate_id": ident, "origin": origin, "intervention_type": "training_strategy",
                "requirement_id": requirement["requirement_id"], "evidence_ids": requirement["evidence_ids"],
                "source_ids": ["owned-reference"] if external else [], "license": "owned",
                "provenance": [{"source_id": "owned-reference", "revision": "owned-v1", "license": "owned", "attribution": "ATHENA owned fixture"}] if external else [],
                "baseline_artifact": "baseline_summary", "language": None, "code": None,
                "configuration": {"steps": 4, "learning_rate": lr}, "expected_outcome": "Unknown; requires actual matched student experiments.",
                "resource_budget": research_budget, "verification_status": "pending", "fixture": True}
    atomic(root/"data/owned-research.json", {"requirement": requirement, "budget": research_budget,
        "sources": [{"source_id": "owned-reference", "repository": "owned:athena-fixture", "revision": "owned-v1", "path": "reference.py",
                     "license": "owned", "attribution": "ATHENA owned fixture", "approved": True, "training_eligible": True,
                     "code": "def reference_learning_rate():\n    return 0.001\n", "fixture": True}],
        "independent_candidate": candidate("independent-fixed", "independent_engineering", .0005),
        "external_candidate": candidate("external-fixed", "external_research", .001)})
    atomic(root/"research-run.json", dict(cfg, research="owned-research.json"))
    return {"status": "created", "fixture": True, "workspace": str(root.resolve()), "config": str((root/"scaffold.json").resolve())}


def dry_run(root):
    """Walk every pre-training stage on fixtures and stop at the owner's training approval."""
    from .supervisor import Supervisor
    import time
    root = Path(root).resolve()
    if not (root/"register.json").exists(): fixture_init(root)
    lab = Supervisor(root/"state", root/"models", root/"data", root/"evaluation"); stages = []
    def stage(name, value): stages.append(dict(stage=name, **value))
    try:
        known = {m["model_id"] for m in lab.store.models()}
        for ident, role in (("fixture-student", "student"), ("fixture-controller", "controller")):
            if ident not in known: lab.register(dict(read(root/"register.json"), model_id=ident, role=role))
        stage("models", {"status": "completed", "student": "fixture-student", "controller": "fixture-controller"})
        service = lab.pipeline()
        ready = service.readiness({"controller_id": "fixture-controller", "student_id": "fixture-student"})
        stage("readiness", {"status": "completed", "production_training_ready": ready["production_training_ready"],
                            "blocked": [c["reason"] for c in ready["checks"] if c["status"] == "blocked"]})
        data = service.prepare_data({"fixture_tokenizer": True})
        stage("datasets", {"status": "completed", "controller_export_records": data["controller"]["export"]["records"],
                           "student_export_records": data["student"]["export"]["records"] if data["student"]["export"] else 0,
                           "student_export": "ready" if data["student"]["export"] else "blocked_until_isolated_codejudge_acceptance",
                           "development_tasks": data["student_development"]["tasks"]})
        study = service.controller().prepare({"controller_id": "fixture-controller", "dataset": "prepared/controller/export.json",
            "diagnostics": "prepared/controller_diagnostics.json", "config": {"mode": "fixture",
            "hyperparameters": {"steps": 2, "sequence_length": 2048}, "budget": {"max_samples": 32, "max_tokens": 65536}}})
        stage("controller_study", {"status": study["state"], "study_id": study["study_id"], "preparation_hash": study["preparation_hash"]})
        run = lab.create(read(root/"research-run.json")); lab.command(run["run_id"], "start", {})
        deadline = time.monotonic()+30
        while lab.store.get(run["run_id"])["state"] not in {"AWAITING_APPROVAL", "FAILED", "BUDGET_EXCEEDED"} and time.monotonic() < deadline: time.sleep(.03)
        run = lab.store.get(run["run_id"])
        stage("student_run", {"status": run["state"], "run_id": run["run_id"], "error": run.get("error")})
        reached = study["state"] == "PREPARED" and run["state"] == "AWAITING_APPROVAL"
        return {"status": "stopped_at_owner_approval" if reached else "incomplete", "fixture": True, "production_training_started": False,
                "optimizer_steps": len(run["metrics"]), "stages": stages}
    finally: lab.close(); lab.store.db.close()


def request(endpoint, method, path, body=None):
    from urllib.parse import urlparse
    parsed = urlparse(endpoint)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"} or parsed.username or parsed.path not in {"", "/"}:
        raise ValueError("LOOPBACK_ENDPOINT_REQUIRED")
    token = os.environ.get("ATHENA_API_KEY")
    if not token: raise ValueError("ATHENA_API_KEY_REQUIRED_OR_USE_NATIVE_CLI")
    req = urllib.request.Request(endpoint.rstrip("/")+"/v1/training-lab"+path,
        data=canonical(body or {}).encode() if method == "POST" else None,
        headers={"Authorization": "Bearer "+token, "Content-Type": "application/json"}, method=method)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=60) as response: return json.load(response)
    except urllib.error.HTTPError as error:
        result = json.load(error)
        raise ValueError(result.get("error", {}).get("code", "GATEWAY_REQUEST_FAILED")) from None


PIPELINE_CONFIG = {"readiness": "/readiness", "data-prepare": "/datasets/prepare", "data-validate": "/datasets/validate",
                   "data-manifest": "/datasets/manifest", "data-export": "/datasets/export", "controller-prepare": "/controller/prepare",
                   "tool": "/tools", "agent": "/agent", "protected-register": "/protected"}


def pipeline_request(args):
    from .contracts import identifier
    name = args.command
    if name in PIPELINE_CONFIG:
        return request(args.endpoint, "POST", PIPELINE_CONFIG[name], read(args.config) if args.config else {})
    if name == "controller-list": return request(args.endpoint, "GET", "/controller")
    identifier(args.id)
    if name == "final-evaluate":
        return request(args.endpoint, "POST", "/runs/"+args.id+"/final-evaluate",
                       {"protocol_id": args.protocol_id, "expected_hash": args.protocol_hash, "execute": args.execute})
    if name == "session": return request(args.endpoint, "GET", "/sessions/"+args.id)
    if name == "session-cancel": return request(args.endpoint, "POST", "/sessions/"+args.id+"/cancel")
    path, action = "/controller/"+args.id, name.removeprefix("controller-")
    if action == "status": return request(args.endpoint, "GET", path)
    if action == "events": return request(args.endpoint, "GET", path+"/events/"+str(args.after))
    body = {"preparation_hash": args.hash} if action in {"approve", "start"} else {}
    if action == "start": body["execute"] = args.execute
    if action == "promote": body = {"adapter_fingerprint": args.adapter_hash}
    return request(args.endpoint, "POST", path+"/"+action, body)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m training_lab")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8090")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init-fixture"); init.add_argument("--workspace", required=True)
    smoke = sub.add_parser("fixture-smoke"); smoke.add_argument("--workspace", required=True)
    dry = sub.add_parser("dry-run"); dry.add_argument("--workspace", required=True)
    for name in ("pc-check", "pc-train"):
        p = sub.add_parser(name); p.add_argument("--workspace", required=True); p.add_argument("--image", required=True)
        if name == "pc-train": p.add_argument("--confirm", default="", help="Owner approval: type TRAIN to allow real weight updates")
    for name in PIPELINE_CONFIG:
        p = sub.add_parser(name); p.add_argument("--config", required=name != "readiness")
    for name in ("controller-status", "controller-events", "controller-approve", "controller-start", "controller-evaluate", "controller-promote", "controller-cancel", "session", "session-cancel"):
        p = sub.add_parser(name); p.add_argument("id")
        if name in {"controller-approve", "controller-start"}: p.add_argument("--hash", required=True)
        if name == "controller-promote": p.add_argument("--adapter-hash", required=True)
        if name == "controller-start": p.add_argument("--execute", action="store_true", help="Owner confirmation: this performs real weight updates")
        if name == "controller-events": p.add_argument("--after", type=int, default=0)
    sub.add_parser("controller-list")
    p = sub.add_parser("final-evaluate"); p.add_argument("id"); p.add_argument("--protocol-id", required=True)
    p.add_argument("--protocol-hash", required=True); p.add_argument("--execute", action="store_true")
    for name in ("serve", "launch"):
        p = sub.add_parser(name); p.add_argument("--workspace", required=True); p.add_argument("--port", type=int, default=8091)
        p.add_argument("--image", help="Already installed immutable sha256 Docker image ID; never pulled")
        p.add_argument("--knowledge-ledger"); p.add_argument("--hardware-snapshot")
        if name == "launch":
            p.add_argument("--gateway", default="build/athena-gateway"); p.add_argument("--gateway-state", default=".athena")
            p.add_argument("--gateway-port", type=int, default=8090)
    for name in ("register", "create"):
        p = sub.add_parser(name); p.add_argument("--config", required=True)
    sub.add_parser("list"); sub.add_parser("status")
    for name in ("inspect", "start", "preflight", "pause", "resume", "cancel", "reject", "propose", "promote", "report", "events", "comparison", "evidence", "research", "feedback", "approve"):
        p = sub.add_parser(name); p.add_argument("run_id")
        if name == "approve": p.add_argument("--plan-id", required=True); p.add_argument("--plan-hash", required=True)
        if name == "events": p.add_argument("--after", type=int, default=0)
    teach = sub.add_parser("teach", help="Local Qwen coding student experiment")
    for field in ("teacher", "student", "goal", "output"):
        teach.add_argument("--"+field, required=True)
    teach.add_argument("--train", action="store_true", help="Run both bounded student fits after planning")
    teach.add_argument("--second-pass", action="store_true", help="Request a second teacher plan after development evaluation")
    teach.add_argument("--improve", action="store_true", help="With --train: train in rounds, check each one and keep only improvements")
    teach.add_argument("--rounds", type=int, choices=range(1, 7), default=4, help="Most rounds with --improve (default: 4)")
    teach.add_argument("--policy", choices=("original","adaptive"), default="adaptive")
    mcp = sub.add_parser("mcp", help="Connect the desktop app or an AI agent to ATHENA on this device; no API key")
    mcp.add_argument("--teacher"); mcp.add_argument("--student")
    mcp.add_argument("--chats", help="Folder for saved chats (default: .athena/chats)")
    mcp.add_argument("--allow-training", action="store_true", help="Owner approval: let the connected agent train new student adapters")
    evaluate = sub.add_parser("tool-eval", help="Score how well the local teacher picks tools (loads the 7B model)")
    evaluate.add_argument("--teacher", required=True)
    sub.add_parser("results", help="Show the recorded student scores")
    get = sub.add_parser("get-teacher", help="Download the 7B teacher model (4.7 GB) and check it")
    get.add_argument("--to", help="Folder to save it in (default: the project folder)")
    sub.add_parser("ask", help="Choose a goal, then plan or train in this terminal")
    args = parser.parse_args(argv)
    try:
        if args.command == "get-teacher":
            from teacher_model.download import main as get_teacher
            return get_teacher(args.to)
        if args.command == "ask":
            from teacher_model.harness.ask import ask
            return ask()
        if args.command == "tool-eval":
            from .chat import tool_eval
            print(json.dumps(tool_eval(args.teacher), indent=2, ensure_ascii=False))
            return 0
        if args.command in {"mcp", "results"}:
            from . import mcp_bridge
            if args.command == "results": mcp_bridge.show_results()
            else:
                signal.signal(signal.SIGTERM, mcp_bridge.interrupted)  # A closed app must not leave training behind.
                mcp_bridge.serve(mcp_bridge.Bridge(args.teacher, args.student, args.allow_training, chats=args.chats))
            return 0
        if args.command == "teach":
            if args.improve and (not args.train or args.second_pass): parser.error("--improve needs --train and can't be used with --second-pass")
            sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"CodeJudge"/"src"))
            try: from teacher_model.harness.session import run
            except ModuleNotFoundError as error:
                if error.name not in {"numpy", "gguf", "llama_cpp"}: raise
                raise ValueError("PACKAGES_MISSING") from None
            result = run(args)
        elif args.command == "init-fixture": result = fixture_init(args.workspace)
        elif args.command == "dry-run": result = dry_run(args.workspace)
        elif args.command in {"pc-check", "pc-train"}:
            from . import pc_training
            result = pc_training.check(args.workspace, args.image) if args.command == "pc-check" else pc_training.run(args.workspace, args.image, args.confirm)
            print(json.dumps(result, indent=2, allow_nan=False))
            return 0 if result["status"] in {"ready", "complete"} else 1
        elif args.command in PIPELINE_CONFIG or args.command.startswith(("controller-", "session", "final-")): result = pipeline_request(args)
        elif args.command == "fixture-smoke":
            # A real backward/update/reload test. Deliberately bypasses the experiment
            # lifecycle and never claims independent code evaluation or run completion.
            from .runtime import train, FixtureStudent
            from .contracts import config, digest, fingerprint
            root = Path(args.workspace).resolve()
            cfg = config(read(root/"fixture-run.json")); out = root/"smoke/adapter"
            if out.exists(): raise ValueError("SMOKE_OUTPUT_EXISTS_PRESERVED")
            metrics = []
            job = {"config": cfg, "dataset": str(root/"data/owned.json"), "base": str(root/"models/fixture-student"),
                   "adapter": str(out), "base_fingerprint": fingerprint(root/"models/fixture-student"), "dataset_hash": digest(read(root/"data/owned.json"))}
            checkpoint = train(job, lambda kind, payload: metrics.append({"type": kind, "payload": payload}), lambda: True)
            reloaded = FixtureStudent(job["base"], cfg["hyperparameters"]["rank"], cfg["seed"], out)
            result = {"fixture": True, "checkpoint": checkpoint, "reload_verified": isinstance(reloaded.generate("x", 2), str),
                      "independent_evaluation": "not_run", "metrics": metrics}
            atomic(root/"smoke/result.json", result)
        elif args.command in {"serve", "launch"}:
            from .service import OwnerLock, server
            from .supervisor import Supervisor
            root = Path(args.workspace).absolute()
            lock = OwnerLock(root/"state")
            lab = Supervisor(root/"state", root/"models", root/"data", root/"evaluation", image=args.image,
                             knowledge_ledger=args.knowledge_ledger, hardware=args.hardware_snapshot)
            token = secrets.token_urlsafe(48) if args.command == "launch" else os.environ.get("ATHENA_LAB_TOKEN")
            http = server(lab, token, args.port); gateway = None
            def stop_service(*_): raise KeyboardInterrupt
            old_term = signal.signal(signal.SIGTERM, stop_service)
            try:
                if args.command == "launch":
                    env = dict(os.environ, ATHENA_LAB_TOKEN=token, ATHENA_LAB_PORT=str(args.port))
                    gateway = subprocess.Popen([args.gateway, "--state", args.gateway_state, "--port", str(args.gateway_port)], env=env)
                print("Training Lab listening on loopback; use the authenticated gateway.", file=sys.stderr)
                http.serve_forever(poll_interval=0.1)
            except KeyboardInterrupt: pass
            finally:
                http.server_close(); lab.close(); lock.close()
                if gateway:
                    gateway.terminate()
                    try: gateway.wait(timeout=5)
                    except subprocess.TimeoutExpired: gateway.kill(); gateway.wait()
                signal.signal(signal.SIGTERM, old_term)
            return 0
        else:
            command = args.command
            if command in {"register", "create"}:
                result = request(args.endpoint, "POST", "/models" if command == "register" else "/runs", read(args.config))
            elif command in {"list", "status"}: result = request(args.endpoint, "GET", "/runs" if command == "list" else "/status")
            else:
                from .contracts import identifier
                identifier(args.run_id)
                read_only = {"inspect", "report", "events", "comparison", "evidence", "research", "feedback"}
                suffix = "" if command == "inspect" else "/"+command
                if command == "events": suffix += "/"+str(args.after)
                body = {"plan_id": args.plan_id, "plan_hash": args.plan_hash} if command == "approve" else {}
                result = request(args.endpoint, "GET" if command in read_only else "POST", "/runs/"+args.run_id+suffix, body)
        print(json.dumps(result, indent=2, allow_nan=False)); return 0
    except (ValueError, OSError) as error:
        code = str(error) if isinstance(error, ValueError) and str(error).isupper() else "LOCAL_OPERATION_FAILED"
        print(json.dumps({"error": {"code": code}}))
        if code == "PACKAGES_MISSING": print("The model packages aren't installed for this Python. Step 3 of readmeinstaller.md shows how.", file=sys.stderr)
        return 1
