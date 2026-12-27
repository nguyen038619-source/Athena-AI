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


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m training_lab")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8090")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init-fixture"); init.add_argument("--workspace", required=True)
    smoke = sub.add_parser("fixture-smoke"); smoke.add_argument("--workspace", required=True)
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
    args = parser.parse_args(argv)
    try:
        if args.command == "init-fixture": result = fixture_init(args.workspace)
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
        print(json.dumps({"error": {"code": code}})); return 1
