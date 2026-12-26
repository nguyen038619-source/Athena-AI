"""Run scientific invariants, integration and CLI tests without installs or network."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
environment = dict(os.environ, PYTHONPATH=str(ROOT))
result = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", str(ROOT / "tests"), "-q"],
                        capture_output=True, text=True, env=environment, timeout=120)
print("\n".join((result.stdout+result.stderr).splitlines()[-20:]))
raise SystemExit(result.returncode)
