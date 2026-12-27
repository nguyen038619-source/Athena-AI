"""Read-only trusted-worker memory sampling; independent of judge confinement."""
import os
from pathlib import Path
import subprocess
import sys


def directory_bytes(path):
    """Total file size; atomic writers may rename a temporary file while we look."""
    total = 0
    for item in Path(path).rglob("*"):
        try:
            if item.is_file(): total += item.stat().st_size
        except FileNotFoundError: continue
    return total


def resident_bytes(pid):
    try:
        if sys.platform.startswith("linux"):
            for line in Path("/proc/"+str(pid)+"/status").read_text().splitlines():
                if line.startswith("VmRSS:"): return int(line.split()[1])*1024
        elif sys.platform == "darwin":
            raw = subprocess.check_output(["ps", "-o", "rss=", "-p", str(pid)], timeout=1, stderr=subprocess.DEVNULL)
            return int(raw.strip())*1024
        elif os.name == "nt":
            import ctypes
            from ctypes import wintypes
            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)]+[(name, ctypes.c_size_t) for name in
                    ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                     "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.OpenProcess.restype = wintypes.HANDLE
            kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            psapi = ctypes.WinDLL("psapi", use_last_error=True)
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
            handle = kernel.OpenProcess(0x0400 | 0x0010, False, pid)
            if not handle: return None
            try:
                counters = Counters(); counters.cb = ctypes.sizeof(counters)
                if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb): return int(counters.WorkingSetSize)
            finally: kernel.CloseHandle(handle)
    except (OSError, ValueError, subprocess.SubprocessError): return None
    return None
