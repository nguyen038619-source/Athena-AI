"""Bounded tooling subprocesses. This is not a candidate execution sandbox."""
import os
import selectors
import signal
import subprocess
import time


def capture(arguments, *, input_bytes=b"", timeout=10.0, max_output=8388608, cwd=None, cancel=None):
    if cancel is not None and cancel.is_set():
        return None, b"", b"", "CANCELLED"
    environment = {"PATH": "/usr/bin:/bin:/opt/homebrew/bin", "LANG": "C", "LC_ALL": "C"}
    # The only caller providing stdin uses a temporary file instead, avoiding a pipe write deadlock.
    if input_bytes:
        raise ValueError("Use a snapshot file, not subprocess stdin")
    try:
        process = subprocess.Popen(arguments, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, cwd=cwd, env=environment, start_new_session=True)
    except OSError:
        return None, b"", b"", "TOOL_UNAVAILABLE"
    stdout, stderr = bytearray(), bytearray()
    reason = None
    deadline = time.monotonic() + timeout
    try:
        with selectors.DefaultSelector() as selector:
            for pipe in (process.stdout, process.stderr):
                os.set_blocking(pipe.fileno(), False)
                selector.register(pipe, selectors.EVENT_READ)
            while selector.get_map():
                if time.monotonic() >= deadline or cancel is not None and cancel.is_set():
                    reason = "CANCELLED" if cancel is not None and cancel.is_set() else "TOOL_TIMEOUT"
                    break
                for key, _ in selector.select(timeout=0.05):
                    chunk = os.read(key.fileobj.fileno(), 65536)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue
                    target = stdout if key.fileobj is process.stdout else stderr
                    remaining = max_output - len(stdout) - len(stderr)
                    target.extend(chunk[:remaining])
                    if len(chunk) > remaining:
                        reason = "TOOL_OUTPUT_LIMIT"
                        break
                if reason:
                    break
    except BaseException:
        reason = "CANCELLED"
        raise
    finally:
        if not reason and process.poll() is None:
            try:
                process.wait(timeout=max(0.01, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                reason = "TOOL_TIMEOUT"
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.wait()
        process.stdout.close()
        process.stderr.close()
    return process.returncode, bytes(stdout), bytes(stderr), reason
