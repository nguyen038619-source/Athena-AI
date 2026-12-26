#!/usr/bin/env python3
"""Real loopback HTTP + independently executable CLI tests. Never prints tokens."""
import http.client
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

build = Path(sys.argv[1]).resolve()
checks = 0

def check(value, message):
    global checks
    checks += 1
    if not value:
        raise RuntimeError(message)

with tempfile.TemporaryDirectory(prefix="athena-http-") as directory:
    state = Path(directory) / "private-state"
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, ATHENA_BASE_URL=base, ATHENA_PROJECT="local", ATHENA_ENVIRONMENT="test", ATHENA_CONFIG=str(Path(directory) / "client.json"))
    env.pop("ATHENA_API_KEY", None)
    bootstrap = subprocess.run([build / "athena-gateway", "--state", state, "--bootstrap"], capture_output=True, text=True, env=env)
    check(bootstrap.returncode == 0, "Bootstrap failed")
    admin = json.loads(bootstrap.stdout)["secret"]
    second = subprocess.run([build / "athena-gateway", "--state", state, "--bootstrap"], capture_output=True, text=True, env=env)
    check(second.returncode != 0, "Bootstrap could run twice")
    server = subprocess.Popen([build / "athena-gateway", "--state", state, "--port", str(port)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)

    def request(method, path, token=None, body=None, extra=None):
        headers = dict(extra or {})
        if token:
            headers["Authorization"] = "Bearer " + token
        if body is not None:
            headers["Content-Type"] = "application/json"
        data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
        req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
        try:
            response = urllib.request.urlopen(req, timeout=5)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            return response.status, json.loads(response.read()), response.headers

    def cli(*args, token=admin, stdin=None):
        current = dict(env, ATHENA_API_KEY=token)
        return subprocess.run([build / "athena", "--json", *args], input=stdin, capture_output=True, text=True, env=current, timeout=15)

    def create(scopes, **overrides):
        spec = dict(name="Disposable integration test", project="local", environment="test", scopes=scopes, expires_at=int(time.time()) + 3600, usage_limit=0)
        spec.update(overrides)
        status, value, _ = request("POST", "/v1/keys", admin, spec)
        check(status == 201 and "secret" in value, "Credential generation failed")
        return value

    try:
        for attempt in range(100):
            try:
                status, value, _ = request("GET", "/health")
                break
            except (OSError, urllib.error.URLError):
                if server.poll() is not None:
                    raise RuntimeError("Gateway exited during startup") from None
                time.sleep(0.05)
        check(status == 200, "HTTP health failed")
        check(request("GET", "/v1/system/status")[0] == 401, "Unauthenticated status accepted")
        check(request("GET", "/v1/system/status", "invalid")[0] == 401, "Invalid credential accepted")
        check(request("POST", "/v1/keys", None, {})[0] == 401, "Unauthenticated issuance accepted")
        key = create(["system:read", "data:evaluate"])
        token = key["secret"]
        check(request("GET", "/v1/system/status", token)[0] == 200, "Valid credential rejected")
        check(request("GET", "/v1/keys", token)[0] == 403, "Ordinary key can manage credentials")
        check(request("GET", "/v1/datasets", token)[0] == 403, "Scope enforcement failed")
        check(request("GET", "/v1/system/status", token, extra={"X-Athena-Project": "other"})[0] == 403, "Project isolation failed")
        check(request("GET", "/v1/system/status", token, extra={"X-Athena-Environment": "live"})[0] == 403, "Environment isolation failed")
        evaluation = dict(dataset_id="training_dataset", model_id="downstream_model", objective="Improve classification accuracy")
        status, value, headers = request("POST", "/v1/evaluation/jobs", token, evaluation)
        check(status == 501 and value["error"]["code"] == "RESEARCH_MODULE_NOT_IMPLEMENTED", "Unavailable backend response failed")
        check(headers["X-Request-ID"] == value["request_id"], "Request identifier mismatch")
        check(headers["Cache-Control"] == "no-store", "No-store missing")
        check(request("POST", "/v1/evaluation/jobs", token, {})[0] == 400, "Schema validation failed")
        check(request("POST", "/v1/evaluation/jobs", token, b"not json")[0] == 400, "Malformed JSON accepted")
        check(request("POST", "/v1/evaluation/jobs", token, b"x" * 65537)[0] == 413, "Payload limit failed")
        check(request("GET", "/v1/not-real", token)[0] == 404, "Unknown route accepted")
        check(request("GET", "/v1/system/status?secret=not-logged", token)[0] == 400, "Query parameters accepted")
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        connection.putrequest("GET", "/v1/system/status")
        connection.putheader("Authorization", "Bearer " + token)
        connection.putheader("Authorization", "Bearer " + token)
        connection.endheaders()
        check(connection.getresponse().status == 400, "Duplicate authorization accepted")
        connection.close()
        for command in [("status",), ("doctor",), ("gateway", "status"), ("auth", "status"), ("research", "status"), ("keys", "list"), ("config", "show")]:
            result = cli(*command)
            check(result.returncode == 0 and isinstance(json.loads(result.stdout), dict), "CLI command failed: " + " ".join(command))
        result = cli("evaluate", "--data", "-", token=token, stdin=json.dumps(evaluation))
        check(result.returncode == 5 and json.loads(result.stdout)["error"]["module"] == "data_evaluation", "CLI stdin/unavailable behavior failed")
        result = cli("evaluate", "--data", "{}", token=token)
        check(result.returncode == 2, "CLI validation exit code failed")
        check(cli("status", token="invalid").returncode == 3, "CLI authentication exit code failed")
        rotation = request("POST", f"/v1/keys/{key['id']}/rotate", admin, {"transition_seconds": 0})
        check(rotation[0] == 201, "HTTP rotation failed")
        check(request("GET", "/v1/auth/status", token)[0] == 401, "Old rotated token accepted")
        next_token = rotation[1]["secret"]
        check(request("GET", "/v1/auth/status", next_token)[0] == 200, "Replacement token rejected")
        check(request("DELETE", "/v1/keys/" + rotation[1]["id"], admin)[0] == 200, "HTTP revocation failed")
        check(request("GET", "/v1/auth/status", next_token)[0] == 401, "Revoked token accepted")
        expired = create(["system:read"], expires_at=int(time.time()) + 2)
        time.sleep(2.1)
        check(request("GET", "/v1/system/status", expired["secret"])[0] == 401, "Expired token accepted")
        rate = create(["system:read"])
        for i in range(60):
            check(request("GET", "/v1/auth/status", rate["secret"])[0] == 200, "Unexpected early rate rejection")
        status, value, headers = request("GET", "/v1/auth/status", rate["secret"])
        check(status == 429 and headers["Retry-After"] == "60", "HTTP rate limit failed")
        status, listing, _ = request("GET", "/v1/keys", admin)
        check(status == 200 and "secret" not in json.dumps(listing), "Credential listing leaked a secret")
        status, metrics, _ = request("GET", "/v1/system/status", admin)
        serialized = json.dumps(metrics)
        check(all(secret not in serialized for secret in [admin, token, next_token]), "Request history leaked credentials")
        for path in state.iterdir():
            if path.is_file() and path.name != "server-verifier.key":
                data = path.read_bytes()
                check(all(secret.encode() not in data for secret in [admin, token, next_token]), "Persistent storage leaked plaintext credentials")
    finally:
        server.send_signal(signal.SIGTERM)
        out, err = server.communicate(timeout=10)
        check(admin not in out + err, "Gateway diagnostics leaked credentials")
    check(server.returncode == 0, "Gateway did not shut down cleanly")
print(f"Passed {checks} real HTTP/CLI checks. Disposable credentials redacted.")
