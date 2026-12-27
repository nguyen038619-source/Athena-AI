"""Real loopback gateway + supervisor + native CLI integration; scaffold only."""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from training_lab.cli import fixture_init
from training_lab.contracts import read
from training_lab.service import server
from training_lab.supervisor import Supervisor


def main():
    build = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else REPO/"build"
    with tempfile.TemporaryDirectory(prefix="athena-lab-http-") as temp:
        root = Path(temp).resolve(); fixture_init(root/"workspace")
        workspace = root/"workspace"
        lab = Supervisor(workspace/"state", workspace/"models", workspace/"data", workspace/"evaluation")
        token = secrets.token_urlsafe(48)
        http = server(lab, token, 0)
        thread = threading.Thread(target=http.serve_forever, daemon=True); thread.start()
        with socket.socket() as sock: sock.bind(("127.0.0.1", 0)); gateway_port = sock.getsockname()[1]
        boot = subprocess.run([str(build/"athena-gateway"), "--state", str(root/"keys"), "--bootstrap"], capture_output=True, check=True)
        credential = json.loads(boot.stdout)["secret"]
        env = dict(os.environ, ATHENA_LAB_PORT=str(http.server_port), ATHENA_LAB_TOKEN=token, ATHENA_API_KEY=credential)
        gateway = subprocess.Popen([str(build/"athena-gateway"), "--state", str(root/"keys"), "--port", str(gateway_port)],
                                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        endpoint = "http://127.0.0.1:"+str(gateway_port)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        def api(method, path, body=None, key=credential):
            req = urllib.request.Request(endpoint+path, method=method, data=json.dumps(body or {}).encode() if method == "POST" else None,
                                         headers={"Authorization": "Bearer "+key, "Content-Type": "application/json"})
            try:
                with opener.open(req, timeout=15) as response: return response.status, json.load(response)
            except urllib.error.HTTPError as error: return error.code, json.load(error)
        prefix = "/v1/training-lab"
        try:
            for _ in range(100):
                try:
                    if api("GET", "/health")[0] == 200: break
                except OSError: time.sleep(.03)
            assert api("GET", prefix+"/status")[0] == 200
            assert api("GET", prefix+"/status", key="invalid")[0] == 401
            status, reader = api("POST", "/v1/keys", {"name": "Lab reader", "project": "local", "environment": "test",
                "scopes": ["lab:read"], "expires_at": int(time.time())+3600, "usage_limit": 0})
            assert status == 201, reader
            assert api("GET", prefix+"/runs", key=reader["secret"])[0] == 200
            assert api("POST", prefix+"/runs", read(workspace/"scaffold.json"), key=reader["secret"])[0] == 403
            assert api("POST", prefix+"/models", read(workspace/"register.json"))[0] == 201
            status, run = api("POST", prefix+"/runs", read(workspace/"scaffold.json"))
            assert status == 201, run
            run_id = run["run_id"]; path = prefix+"/runs/"+run_id
            assert api("POST", path+"/start")[0] == 200
            for _ in range(200):
                status, run = api("GET", path)
                if run["state"] in {"AWAITING_APPROVAL", "FAILED"}: break
                time.sleep(.03)
            assert run["state"] == "AWAITING_APPROVAL", run.get("error")
            assert api("POST", path+"/approve", {"plan_id": run["plan"]["plan_id"], "plan_hash": "old"})[1]["error"]["code"] == "STALE_APPROVAL"
            assert api("POST", path+"/approve", {"plan_id": run["plan"]["plan_id"], "plan_hash": run["plan_hash"]})[1]["error"]["code"] == "SCAFFOLD_TRAINING_UNAVAILABLE"
            events = api("GET", path+"/events/0")[1]
            assert events["cursor"] > 0
            assert not api("GET", path+"/events/"+str(events["cursor"]))[1]["events"]
            result = subprocess.run([str(build/"athena"), "--endpoint", endpoint, "--json", "lab", "inspect", run_id], env=env, capture_output=True, check=True)
            assert json.loads(result.stdout)["run_id"] == run_id
            status, operator = api("POST", "/v1/keys", {"name": "Lab operator", "project": "local", "environment": "test",
                "scopes": ["lab:read", "lab:operate"], "expires_at": int(time.time())+3600, "usage_limit": 0})
            assert status == 201
            assert api("POST", path+"/approve", {}, key=operator["secret"])[0] == 403
            assert api("POST", path+"/promote", {}, key=operator["secret"])[0] == 403
            # Pre-training pipeline through the same authenticated boundary; nothing trains.
            assert api("POST", prefix+"/models", dict(read(workspace/"register.json"), model_id="fixture-controller", role="controller"))[0] == 201
            status, ready = api("POST", prefix+"/readiness")
            assert status == 200 and ready["production_training_ready"] is False, ready
            status, data = api("POST", prefix+"/datasets/prepare", {"fixture_tokenizer": True})
            assert status == 200 and data["controller"]["export"]["records"] == 74, data
            status, study = api("POST", prefix+"/controller/prepare", {"controller_id": "fixture-controller", "dataset": "prepared/controller/export.json",
                "diagnostics": "prepared/controller_diagnostics.json", "config": {"mode": "fixture", "hyperparameters": {"steps": 1, "sequence_length": 2048},
                "budget": {"max_samples": 32, "max_tokens": 65536}}})
            assert status == 201 and study["state"] == "PREPARED", study
            start = {"preparation_hash": study["preparation_hash"], "execute": True}
            assert api("POST", prefix+"/controller/"+study["study_id"]+"/start", start, key=operator["secret"])[0] == 403
            assert api("POST", path+"/final-evaluate", {}, key=operator["secret"])[0] == 403
            assert api("POST", prefix+"/controller/"+study["study_id"]+"/start", start)[1]["error"]["code"] == "CONTROLLER_APPROVAL_REQUIRED"
            for command in (["lab", "controller-status", study["study_id"]], ["lab", "controller-list"], ["lab", "readiness"]):
                result = subprocess.run([str(build/"athena"), "--endpoint", endpoint, "--json"]+command, env=env, capture_output=True)
                assert result.returncode == 0, result.stderr.decode()[-500:]
            if "--desktop" in sys.argv:
                desktop = build/"athena-desktop.app/Contents/MacOS/athena-desktop"
                ui_env = dict(env, ATHENA_BASE_URL=endpoint, ATHENA_UI_TEST_GATEWAY="1", ATHENA_UI_TEST_LAB="1")
                result = subprocess.run([str(desktop), "--self-test"], env=ui_env, capture_output=True, timeout=60)
                if result.returncode: raise AssertionError("Native self-test failed: "+result.stderr.decode()[-1500:])
                assert b"self-tests passed" in result.stdout
            assert api("POST", path+"/cancel")[1]["state"] == "CANCELLED"
            report = api("GET", path+"/report")[1]
            assert report["state"] == "CANCELLED" and (workspace/"state/runs"/run_id/"events.jsonl").exists()
            print("Gateway, auth scopes, native CLI, scaffold lifecycle, approval rejection, event reconnect, report export and pre-training pipeline passed."+
                  (" Native desktop controls passed." if "--desktop" in sys.argv else ""))
        finally:
            gateway.terminate(); gateway.wait(timeout=5)
            http.shutdown(); http.server_close(); thread.join(timeout=2); lab.close(); lab.store.db.close()


if __name__ == "__main__": main()
