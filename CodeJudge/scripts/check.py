"""Repeatable package checks, offline wheel install and local editor checks."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def run(args, cwd=ROOT, env=None, expected=0):
    result = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, timeout=60)
    output = (result.stdout + result.stderr).splitlines()
    print("$ " + " ".join(str(a) for a in args[:4]))
    print("\n".join(output[-20:]))
    if result.returncode != expected:
        raise SystemExit("Check failed (exit " + str(result.returncode) + ")")
    return result


run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"])
with tempfile.TemporaryDirectory(prefix="codejudge-install-") as directory:
    run([sys.executable, "-m", "pip", "wheel", "--no-index", "--no-deps", "--no-build-isolation", "--wheel-dir", directory, str(ROOT)])
    wheel = next(Path(directory).glob("*.whl"))
    site = Path(directory) / "site"
    run([sys.executable, "-m", "pip", "install", "--no-index", "--no-deps", "--target", str(site), str(wheel)])
    environment = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(site)}
    cli = site / "bin" / "athena-judge"
    # Run the installed script outside the source tree, with schemas from the installed wheel.
    result = run([str(cli), "analyze", str(ROOT / "examples/linear.py"), "--format", "json"], cwd=directory, env=environment)
    assert json.loads(result.stdout)["status"] == "completed"
    run([str(cli), "test", str(ROOT / "examples/linear.py"), "--problem", str(ROOT / "examples/problem.json"), "--authorize-execution", "--format", "json"], cwd=directory, env=environment, expected=4)
if shutil.which("node"):
    run(["node", "editors/vscode/scripts/build.cjs"])
    run(["node", "--test", "editors/vscode/tests/protocol.cjs", "editors/vscode/tests/extension.cjs"])
    run([sys.executable, "scripts/package_editor.py"])
else:
    print("SKIP: Node unavailable; editor build and host tests not run.")
