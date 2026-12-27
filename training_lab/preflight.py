"""Read-only host readiness; actual measurements never imply model compatibility."""
from datetime import datetime, timezone
import os
from pathlib import Path
import platform
import shutil
import subprocess
from .contracts import VERSION, read, digest
from .runtime import environment
from . import integrations


def memory_snapshot():
    total = available = None; method = "unavailable"
    try:
        if platform.system() == "Linux":
            values = {}
            for line in Path("/proc/meminfo").read_text().splitlines():
                key, rest = line.split(":", 1); values[key] = int(rest.strip().split()[0])*1024
            total, available, method = values.get("MemTotal"), values.get("MemAvailable"), "proc-meminfo"
        elif platform.system() == "Darwin":
            total = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], timeout=2, stderr=subprocess.DEVNULL))
            # No guessed 'available' value from total RAM or incomplete vm_stat categories.
            method = "sysctl-hw.memsize; available-memory-unknown"
        elif os.name == "nt":
            import ctypes
            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)]+[(name, ctypes.c_ulonglong) for name in
                    ("total_physical", "available_physical", "total_page", "available_page", "total_virtual", "available_virtual", "extended")]
            status = Status(); status.length = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                total, available, method = int(status.total_physical), int(status.available_physical), "GlobalMemoryStatusEx"
    except (OSError, ValueError, subprocess.SubprocessError): pass
    return {"total_bytes": total, "available_bytes": available, "unit": "bytes", "source": method,
            "status": "observed" if total is not None else "unavailable"}


def hardware_graph(snapshot_path=None):
    from athena_knowledge.integration import hardware_reference
    if snapshot_path:
        data = read(snapshot_path)
    else:
        binary = integrations.REPO/"build"/"athena"
        if os.name == "nt": binary = binary.with_suffix(".exe")
        if not binary.is_file(): return {"status": "unavailable", "reason": "NATIVE_COLLECTOR_NOT_BUILT"}
        try:
            import json
            data = json.loads(subprocess.check_output([str(binary), "hardware", "scan", "--json"], timeout=8, stderr=subprocess.DEVNULL))
        except (OSError, ValueError, subprocess.SubprocessError):
            return {"status": "unavailable", "reason": "NATIVE_COLLECTOR_FAILED"}
    reference = hardware_reference(data)
    return {"status": "available", "reference": reference, "snapshot": data}


def inspect_environment(state_root, *, image=None, hardware=None):
    from .isolation import DockerRunner
    from dataclasses import asdict
    state_root = Path(state_root).resolve(); state_root.mkdir(parents=True, exist_ok=True)
    env = environment(); cuda = {"available": env["cuda"], "total_bytes": env["gpu_memory_bytes"],
                                 "free_bytes": None, "source": "torch.cuda" if env["dependencies"]["torch"] else "unavailable", "unit": "bytes"}
    if env["cuda"]:
        try:
            import torch
            free, total = torch.cuda.mem_get_info(); cuda.update(free_bytes=int(free), total_bytes=int(total))
        except (RuntimeError, AttributeError): pass
    capability = DockerRunner(image).probe()
    return {"schema_version": VERSION, "observed_at": datetime.now(timezone.utc).isoformat(),
            "platform": {"system": platform.system(), "machine": platform.machine(), "python": platform.python_version()},
            "runtime": env, "system_memory": memory_snapshot(), "gpu_memory": cuda,
            "storage": {"free_bytes": shutil.disk_usage(state_root).free, "unit": "bytes", "source": "disk_usage"},
            "hardware": hardware_graph(hardware), "isolation": dict(asdict(capability), guarantees=sorted(capability.guarantees)),
            "production_training_started": False,
            "limitations": ["Device visibility does not establish a model fits or is trainable.",
                            "Target Windows/WSL2 GPU behavior must be measured on that machine.",
                            "No memory/throughput estimate replaces an explicitly approved model smoke test."]}


def gpu_smoke_observed(lab):
    """Only a completed, reloaded, non-fixture CUDA job on this workspace counts."""
    for run in lab.store.list():
        hp = run["manifest"]["config"]["hyperparameters"]
        if run["state"] == "COMPLETE" and not run["fixture"] and hp["device"] == "cuda": return True
    for status in lab.pipeline().controller().root.glob("controller_*/status.json"):
        study = read(status)
        if not study["fixture"] and study["config"]["hyperparameters"]["device"] == "cuda" and (study.get("checkpoint") or {}).get("reload_verified") is True: return True
    return False


def readiness(lab, *, controller_id=None, student_id=None):
    report = inspect_environment(lab.store.root, image=lab.image, hardware=lab.hardware)
    checks = []
    def add(name, passed, reason): checks.append({"id": name, "status": "ready" if passed else "blocked", "reason": None if passed else reason})
    add("ml_dependencies", all(report["runtime"]["dependencies"].values()), "ML_DEPENDENCIES_NOT_INSTALLED")
    add("isolated_execution", report["isolation"]["available"], report["isolation"]["reason"] or "ISOLATION_UNAVAILABLE")
    models = lab.store.models()
    for role, ident in (("controller", controller_id), ("student", student_id)):
        expected = "teacher" if role == "controller" else "student"
        found = next((m for m in models if m["model_id"] == ident and m.get("role") == expected), None) if ident else None
        add(role+"_model", found is not None and found.get("backend") == "local_peft", "APPROVED_PRETRAINED_"+role.upper()+"_NOT_SELECTED")
    add("gpu_smoke", gpu_smoke_observed(lab), "OWNER_APPROVED_TARGET_GPU_SMOKE_REQUIRED")
    report.update(checks=checks, production_training_ready=all(c["status"] == "ready" for c in checks),
                  phase="PRETRAINING_READINESS", requires_owner_training_approval=True)
    return report
