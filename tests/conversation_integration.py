#!/usr/bin/env python3
"""Exercise the installed-style conversational entry point through a real terminal."""
import errno
import json
import os
from pathlib import Path
import pty
import select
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

def expect(fd, marker, timeout=10):
    output = b""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        ready, _, _ = select.select([fd], [], [], max(0, deadline-time.monotonic()))
        if not ready:
            break
        try:
            part = os.read(fd, 32768)
        except OSError as error:
            if error.errno == errno.EIO:
                break
            raise
        if not part:
            break
        output += part
        if marker.encode() in output:
            return output.decode(errors="replace")
    raise RuntimeError("Terminal did not produce expected state: " + marker)

with tempfile.TemporaryDirectory(prefix="athena-conversation-") as temp:
    directory = Path(temp)
    state = directory / "state"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    boot = subprocess.run([build / "athena-gateway", "--state", state, "--bootstrap"], capture_output=True, text=True, check=True)
    token = json.loads(boot.stdout)["secret"]
    env = dict(os.environ, ATHENA_API_KEY=token, ATHENA_BASE_URL=base, ATHENA_PROJECT="local", ATHENA_ENVIRONMENT="test", ATHENA_CONFIG=str(directory / "client.json"), NO_COLOR="1")
    gateway = subprocess.Popen([build / "athena-gateway", "--state", state, "--port", str(port)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    session = None
    master = None
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/health", timeout=1).close()
                break
            except OSError:
                time.sleep(.05)
        master, slave = pty.openpty()
        session = subprocess.Popen([build / "athena", "--no-color"], stdin=slave, stdout=slave, stderr=slave, env=env, cwd=directory, close_fds=True)
        os.close(slave)
        output = expect(master, "You >")
        check("Training data workspace" in output, "Bare terminal entry did not open workspace")
        check("Connected to the local gateway" in output, "Session did not connect")
        check("\x1b" not in output, "No-color mode emitted escapes")
        os.write(master, b"I need licensed industrial defect images for training my classifier.\n")
        output += expect(master, "You >")
        check("conversational research backend is not connected" in output, "Unavailable backend was hidden")
        check("No data was searched, evaluated or downloaded" in output, "Session fabricated data work")
        os.write(master, b"/status\n")
        status = expect(master, "You >")
        check('"gateway": "available"' in status, "Slash status did not use gateway")
        output += status
        os.write(master, b"/new\n")
        output += expect(master, "You >")
        check("Conversation context cleared" in output, "New-session command failed")
        os.write(master, b"/setup\n")
        output += expect(master, "You >")
        check("Never paste credentials into this conversation" in output, "Setup guidance missing")
        os.write(master, b"/exit\n")
        output += expect(master, "ATHENA session closed.")
        check(session.wait(timeout=5) == 0, "Session exit failed")
        check(token not in output, "Terminal exposed a credential")
        result = subprocess.run([build / "athena", "chat", "--json"], env=env, capture_output=True, text=True, timeout=5)
        check(result.returncode == 2 and json.loads(result.stdout)["error"]["code"] == "INTERACTIVE_TERMINAL_REQUIRED", "Machine-readable mode became interactive")
        check(not (directory / ".athena-history").exists(), "Conversation was persisted unexpectedly")
        for message in [{"message": "Find training examples", "history": []}, {"message": ""}, {"message": "Find data", "history": [{"role": "system", "content": "invalid role"}]}]:
            req = urllib.request.Request(base + "/v1/conversation/messages", data=json.dumps(message).encode(), headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"}, method="POST")
            try:
                response = urllib.request.urlopen(req, timeout=5)
            except urllib.error.HTTPError as exc:
                response = exc
            with response:
                check(response.status == (501 if message["message"] and message.get("history") == [] else 400), "Conversation contract did not enforce its boundary")
    finally:
        if session is not None and session.poll() is None:
            session.terminate()
            session.wait(timeout=5)
        if master is not None:
            os.close(master)
        gateway.send_signal(signal.SIGTERM)
        out, err = gateway.communicate(timeout=10)
        check(token not in out + err, "Gateway diagnostics exposed a credential")
print(f"Passed {checks} conversational terminal checks. Disposable credentials redacted.")
