"""Internal loopback JSON bridge. External access stays behind KeyForge gateway."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import os
from pathlib import Path
import re
from .contracts import VERSION, fields, loads, bounded, identifier
from .supervisor import Supervisor


class OwnerLock:
    """Reject a second supervisor, including on Windows."""
    def __init__(self, root):
        Path(root).mkdir(parents=True, exist_ok=True, mode=0o700)
        self.stream = (Path(root)/"supervisor.lock").open("a+b")
        self.stream.write(b"0"); self.stream.flush(); self.stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            self.stream.close(); raise ValueError("SUPERVISOR_ALREADY_RUNNING") from error

    def close(self): self.stream.close()


def pipeline_route(lab, method, path, body):
    """Pre-training operations. None means the path belongs to the run routes."""
    service = lab.pipeline()
    if path == "/readiness":
        if method == "POST": return 200, service.readiness(body)
        saved = lab.store.root/"readiness.json"
        if not saved.is_file(): return 200, {"status": "not_available", "reason": "READINESS_NOT_RUN"}
        from .contracts import read
        return 200, read(saved)
    if path == "/controller" and method == "GET": return 200, {"studies": service.studies()}
    if method == "POST":
        if path == "/datasets/prepare": return 200, service.prepare_data(body)
        match = re.fullmatch(r"/datasets/(validate|manifest|export)", path)
        if match: return 200, service.dataset(match[1], body)
        if path == "/controller/prepare": return 201, service.controller().prepare(body)
        if path == "/tools": return 200, service.tool_call(body)
        if path == "/agent": return 202, service.start_agent(body)
        if path == "/protected": return 201, service.protected().register(body)
        match = re.fullmatch(r"/sessions/([A-Za-z0-9_-]{1,96})/cancel", path)
        if match: fields(body, ()); return 200, service.cancel_session(match[1])
        match = re.fullmatch(r"/controller/([A-Za-z0-9_-]{1,96})/(approve|start|evaluate|promote|cancel)", path)
        if match: return 200, service.controller_action(match[1], match[2], body)
        match = re.fullmatch(r"/runs/([A-Za-z0-9_-]{1,96})/final-evaluate", path)
        if match: return 202, service.final_evaluate(match[1], body)
        return None
    match = re.fullmatch(r"/sessions/([A-Za-z0-9_-]{1,96})", path)
    if match: return 200, service.session(match[1])
    match = re.fullmatch(r"/controller/([A-Za-z0-9_-]{1,96})(?:/events/([0-9]{1,15}))?", path)
    if match:
        controller = service.controller()
        if not (controller.root/match[1]/"status.json").is_file(): return 404, {"error": {"code": "CONTROLLER_STUDY_NOT_FOUND"}}
        return 200, controller.events(match[1], int(match[2])) if match[2] else controller.status(match[1])
    return None


def route(lab, method, path, body):
    prefix = "/v1/training-lab"
    if path == prefix+"/status" and method == "GET":
        return 200, lab.capabilities()
    if path == prefix+"/models":
        if method == "GET": return 200, {"models": lab.store.models()}
        if method == "POST": return 201, lab.register(body)
    if path == prefix+"/runs":
        if method == "POST": return 201, lab.create(body)
        if method == "GET": return 200, {"runs": [{"run_id": r["run_id"], "state": r["state"], "fixture": r["fixture"], "created_at": r["created_at"]} for r in lab.store.list()]}
    if path == prefix+"/knowledge/profile" and method == "POST":
        fields(body, ("scope",)); return 200, lab.knowledge.profile(body["scope"])
    if path == prefix+"/knowledge/impression" and method == "POST":
        fields(body, ("evidence_id",)); return 200, lab.knowledge.impression(body["evidence_id"])
    result = pipeline_route(lab, method, path[len(prefix):], body) if path.startswith(prefix+"/") else None
    if result is not None: return result
    artifact_match = re.fullmatch(re.escape(prefix)+r"/runs/([A-Za-z0-9_-]{1,96})/artifact/([a-z-]+)", path)
    if artifact_match and method == "GET":
        run_id, artifact = artifact_match.groups(); lab.store.get(run_id)
        allowed = {"manifest": "manifest.json", "plan": "plan.json", "preflight": "preflight.json",
                   "checkpoint": "candidate/checkpoint_manifest.json", "baseline-metrics": "baseline/metrics.json",
                   "candidate-metrics": "candidate/metrics.json", "comparison": "comparison/metrics.json", "metrics-series": "comparison/plots.json",
                   "research": "research/selection.json", "feedback": "feedback/summary.json", "student-metadata": "student_metadata.json"}
        if artifact not in allowed: raise ValueError("ARTIFACT_NOT_EXPOSED")
        from .contracts import read
        file = lab.store.path(run_id, allowed[artifact])
        if not file.is_file(): return 404, {"error": {"code": "ARTIFACT_NOT_AVAILABLE"}}
        return 200, {"artifact_id": artifact, "artifact": read(file)}
    match = re.fullmatch(re.escape(prefix)+r"/runs/([A-Za-z0-9_-]{1,96})(?:/([a-z-]+)(?:/([0-9]+))?)?", path)
    if not match: return 404, {"error": {"code": "RESOURCE_NOT_FOUND"}}
    run_id, action, cursor = match.groups()
    if method == "GET":
        if action is None: return 200, lab.status(run_id)
        if action == "events":
            after = bounded(int(cursor or 0), 0, 2**53, True)
            events = lab.store.events(run_id, after)
            return 200, {"events": events, "cursor": events[-1]["sequence"] if events else after}
        if action == "comparison": return 200, {"comparison": lab.store.get(run_id)["comparison"]}
        if action == "research": return 200, {"research": lab.store.get(run_id).get("research", {"status": "not_available"})}
        if action == "feedback": return 200, {"feedback": lab.store.get(run_id).get("feedback", {"status": "not_available"})}
        if action == "report": return 200, lab.store.export(run_id)
        if action == "evidence":
            run = lab.store.get(run_id)
            results = {}
            for branch in ("baseline", "candidate"):
                path = lab.store.path(run_id, branch+"/results.json")
                if path.exists():
                    from .contracts import read
                    results[branch] = read(path)
            return 200, {"evidence": results}
    if method == "POST" and cursor is None:
        if action == "preflight":
            fields(body, ())
            # Preflight loads GPU packages and must obey the same exclusive worker gate.
            with lab.gate:
                if lab.active: raise ValueError("GPU_JOB_ALREADY_ACTIVE")
                return 200, lab.preflight(run_id)
        lab.command(run_id, action, body)
        return 200, lab.status(run_id)
    return 404, {"error": {"code": "RESOURCE_NOT_FOUND"}}


def server(lab, token, port):
    if not isinstance(token, str) or len(token) < 32: raise ValueError("INTERNAL_SESSION_TOKEN_REQUIRED")
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"
        def log_message(self, *args): pass
        def do_GET(self): self.handle_json()
        def do_POST(self): self.handle_json()
        def handle_json(self):
            from .contracts import canonical
            self.connection.settimeout(5)
            status, result = 500, {"error": {"code": "INTERNAL_LAB_ERROR"}}
            try:
                auth = self.headers.get_all("Authorization", [])
                if len(auth) != 1 or not hmac.compare_digest(auth[0], "Bearer "+token):
                    status, result = 401, {"error": {"code": "INVALID_INTERNAL_SESSION"}}
                elif self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) > 1:
                    raise ValueError("AMBIGUOUS_REQUEST")
                else:
                    size = int(self.headers.get("Content-Length", "0"))
                    if not 0 <= size <= 65536: raise ValueError("REQUEST_TOO_LARGE")
                    if self.command == "POST" and self.headers.get("Content-Type") != "application/json": raise ValueError("INVALID_CONTENT_TYPE")
                    body = loads(self.rfile.read(size)) if size else {}
                    status, result = route(lab, self.command, self.path, body)
            except ValueError as error:
                code = str(error) if str(error).isupper() and len(str(error)) < 128 else "INVALID_REQUEST"
                status, result = 400, {"error": {"code": code, "message": code.replace("_", " ").capitalize()}}
            except Exception:
                status, result = 500, {"error": {"code": "LOCAL_LAB_OPERATION_FAILED"}}
            payload = canonical(result).encode()
            self.send_response(status); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload))); self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(payload)
    class Server(ThreadingHTTPServer):
        daemon_threads = True
        request_queue_size = 8
    return Server(("127.0.0.1", port), Handler)
