"""Python-only CodeJudge adapter using an operator-provisioned local Docker image.

No image pull, host execution fallback, evaluator mount or daemon socket mount.
Capability remains unavailable unless a bounded container probe succeeds.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from codejudge.contracts import RunResult
from codejudge.isolation import CapturedRun, IsolationCapability, REQUIRED_GUARANTEES


class DockerRunner:
    def __init__(self, image=None, namespace=None):
        self.image = image
        self.namespace = namespace or uuid.uuid4().hex
        self._capability = IsolationCapability(False, "docker", None, frozenset(), "ISOLATION_NOT_PROBED")
        self.startup_seconds = 0.0

    def flags(self, name, limits):
        return ["docker", "run", "--pull=never", "--name", name, "--network=none", "--read-only",
                "--label=athena.training_job="+self.namespace,
                "--cap-drop=ALL", "--security-opt=no-new-privileges",
                "--security-opt=seccomp=builtin",  # Docker Desktop's daemon default can be "unconfined".
                "--user=65534:65534",
                "--pids-limit="+str(limits.processes), "--memory="+str(limits.memory_bytes),
                "--memory-swap="+str(limits.memory_bytes), "--cpus=1", "--ulimit", "core=0",
                "--ulimit", "nofile=64:64", "--ulimit", "cpu="+str(max(1, int(limits.time_seconds)+1)),
                "--tmpfs=/tmp:rw,noexec,nosuid,size=16m", "--workdir=/tmp", "--log-driver=none", "-i"]

    def probe(self):
        from codejudge.judging import Limits
        reason = "DOCKER_OR_PINNED_IMAGE_UNAVAILABLE"
        try:
            if not shutil.which("docker") or not isinstance(self.image, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", self.image):
                raise ValueError(reason)
            info = json.loads(subprocess.check_output(["docker", "info", "--format", "{{json .}}"], timeout=15, stderr=subprocess.DEVNULL))
            if info.get("OSType") != "linux" or not any("seccomp" in v for v in info.get("SecurityOptions", [])):
                raise ValueError("DOCKER_SECCOMP_REQUIRED")
            subprocess.run(["docker", "image", "inspect", self.image], check=True, timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            limits = Limits(time_seconds=3, processes=16)
            code = """import os,socket
assert os.getuid()==65534
assert 'Seccomp:\\t2' in open('/proc/self/status').read()
assert 'NoNewPrivs:\\t1' in open('/proc/self/status').read()
assert int(open('/sys/fs/cgroup/memory.max').read())==134217728
assert int(open('/sys/fs/cgroup/pids.max').read())==16
assert len(open('/proc/net/route').readlines())<=1
try: open('/host-write-test','w'); raise AssertionError('writable root')
except OSError: pass
assert not os.path.exists('/var/run/docker.sock')
print('ISOLATION_PROBE_OK')
"""
            name = "athena-probe-" + uuid.uuid4().hex; started = time.monotonic()
            try:
                result = subprocess.run(self.flags(name, limits)+["--entrypoint=python3", self.image, "-I", "-c", code],
                                        capture_output=True, timeout=15)
                if result.returncode or result.stdout.strip() != b"ISOLATION_PROBE_OK": raise ValueError("ISOLATION_PROBE_FAILED")
                # Container start-up is not the program's fault: allow twice the measured cost, at most 10 s.
                self.startup_seconds = min(10.0, 2*(time.monotonic()-started))
            finally: self.remove(name)
            self._capability = IsolationCapability(True, "docker-python", str(info.get("ServerVersion")), REQUIRED_GUARANTEES)
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            safe = str(error) if isinstance(error, ValueError) else reason
            self._capability = IsolationCapability(False, "docker-python", None, frozenset(), safe)
        return self._capability

    def capability(self): return self._capability

    def remove(self, name):
        try: subprocess.run(["docker", "rm", "-f", name], timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError): pass

    def prepare(self, source, limits, *, cancel=None):
        if not self.capability().available: raise ValueError("ISOLATION_UNAVAILABLE")
        if source.language != "python": return None, RunResult("inconclusive", reason="ISOLATED_CPP_UNAVAILABLE")
        folder = Path(tempfile.mkdtemp(prefix="athena-judge-"))
        folder.chmod(0o755)
        (folder / "main.py").write_text(source.text)
        (folder / "main.py").chmod(0o444)
        return folder, RunResult("accepted")

    def run(self, artifact, input_bytes, limits, *, cancel=None):
        name = "athena-judge-"+uuid.uuid4().hex
        args = self.flags(name, limits)+["--mount", "type=bind,src="+str(artifact)+",dst=/source,readonly",
                                       "--entrypoint=python3", self.image, "-I", "-B", "/source/main.py"]
        started = time.monotonic()
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        output, too_much = bytearray(), threading.Event()
        def drain(stream, keep):
            total = 0
            while True:
                block = stream.read(4096)
                if not block: break
                total += len(block)
                if keep and len(output) < limits.output_bytes: output.extend(block[:limits.output_bytes-len(output)])
                if total > limits.output_bytes: too_much.set()
        def feed():
            try: proc.stdin.write(input_bytes); proc.stdin.close()
            except (BrokenPipeError, OSError): pass
        threads = [threading.Thread(target=drain, args=(proc.stdout, True), daemon=True),
                   threading.Thread(target=drain, args=(proc.stderr, False), daemon=True), threading.Thread(target=feed, daemon=True)]
        for t in threads: t.start()
        verdict, reason = "accepted", None
        try:
            while proc.poll() is None:
                if cancel is not None and cancel.is_set(): verdict, reason = "inconclusive", "CANCELLED"; break
                if too_much.is_set(): verdict = "output_limit"; break
                if time.monotonic()-started > limits.time_seconds+self.startup_seconds: verdict = "timeout"; break
                time.sleep(0.01)
            if proc.poll() is None: self.remove(name); proc.kill()
            proc.wait(timeout=5)
            for t in threads: t.join(timeout=1)
            if too_much.is_set(): verdict = "output_limit"
            if verdict == "accepted" and proc.returncode:
                verdict = "runtime_error" if proc.returncode not in {125, 126, 127} else "infrastructure_error"
                if proc.returncode == 152: verdict = "timeout"  # SIGXCPU: the CPU-time limit still applies in full.
                elif proc.returncode == 137: reason = "CPU_OR_MEMORY_LIMIT_KILLED"
            return CapturedRun(RunResult(verdict, exit_status=proc.returncode, wall_seconds=time.monotonic()-started,
                                         output_truncated=too_much.is_set(), reason=reason), bytes(output))
        finally:
            self.remove(name)
            if proc.poll() is None: proc.kill(); proc.wait(timeout=5)
            for pipe in (proc.stdin, proc.stdout, proc.stderr): pipe.close()

    def cleanup(self, artifact):
        if artifact is not None: shutil.rmtree(artifact)

    def benchmark(self, source, problem, report, *, repetitions=3, warmups=1, max_budget_seconds=30, cancel=None):
        """Measure actual correct container runs; no invented CPU/RSS or scaling."""
        from dataclasses import replace
        import statistics
        from codejudge.contracts import Metric
        from codejudge.judging import check_output
        if not self.capability().available:
            return replace(report, status="inconclusive", performance=(), limitations=report.limitations+("ISOLATION_UNAVAILABLE",))
        if (report.source_hash != source.hash or report.status != "completed" or not report.test_results or
            any(r.run.verdict != "accepted" for r in report.test_results)):
            return replace(report, status="inconclusive", performance=(), limitations=report.limitations+("CORRECTNESS_REQUIRED_BEFORE_BENCHMARK",))
        deadline = time.monotonic()+max_budget_seconds
        class Budget:
            def is_set(self): return time.monotonic() >= deadline or cancel is not None and cancel.is_set()
        budget = Budget(); artifact = None; values = []; attempted = 0; reason = None
        try:
            artifact, compiled = self.prepare(source, problem.limits, cancel=budget)
            if compiled.verdict != "accepted": reason = compiled.reason or "BENCHMARK_PREPARE_FAILED"
            else:
                for repetition in range(warmups+repetitions):
                    for fixture in problem.tests:
                        if budget.is_set(): reason = "BENCHMARK_CANCELLED_OR_BUDGET_EXCEEDED"; break
                        capture = self.run(artifact, fixture.input, problem.limits, cancel=budget)
                        attempted += 1
                        if capture.result.verdict != "accepted" or not check_output(capture.stdout, fixture.expected, problem.checker):
                            reason = "BENCHMARK_CORRECTNESS_OR_RESOURCE_FAILURE"; break
                        if repetition >= warmups:
                            if capture.result.wall_seconds is None: reason = "RUNNER_TIMING_UNAVAILABLE"; break
                            values.append(capture.result.wall_seconds)
                    if reason: break
        finally:
            if artifact is not None: self.cleanup(artifact)
        note = ("Container wall time includes startup; compilation/preparation is excluded. CPU time and peak RSS are unmeasured.",
                "Warmups="+str(warmups)+" repetitions="+str(repetitions)+" attempted="+str(attempted)+" measured="+str(len(values))+"; no scaling/asymptotic proof.")
        if reason:
            return replace(report, status="inconclusive", performance=(), limitations=report.limitations+note+(reason,))
        median = statistics.median(values)
        metrics = (Metric("wall_time", median, "seconds", "docker-container-wall-includes-startup", "measured"),
                   Metric("wall_time_mad", statistics.median(abs(v-median) for v in values), "seconds", "median-absolute-deviation", "measured"),
                   Metric("wall_samples", len(values), "count", "successful-post-warmup-container-runs", "measured"),
                   Metric("cpu_time", None, "seconds", "docker-runner", "unavailable", "RUNNER_COUNTER_UNAVAILABLE"),
                   Metric("peak_rss", None, "bytes", "docker-runner", "unavailable", "RUNNER_COUNTER_UNAVAILABLE"))
        return replace(report, performance=metrics, limitations=report.limitations+note,
                       unsupported_metrics=report.unsupported_metrics+("empirical_scaling",))


def cleanup_job(namespace):
    """Supervisor cleanup also runs after a worker is forcibly terminated."""
    if not shutil.which("docker"): return
    try:
        ids = subprocess.check_output(["docker", "ps", "-aq", "--filter", "label=athena.training_job="+namespace],
                                      timeout=5, stderr=subprocess.DEVNULL).decode().split()
        for ident in ids[:128]:
            if re.fullmatch("[0-9a-f]{12,64}", ident):
                subprocess.run(["docker", "rm", "-f", ident], timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError): pass
