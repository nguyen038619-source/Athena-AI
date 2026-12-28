"""Run every offline check, several at a time: python3 scripts/check_all.py [--desktop]"""
import importlib.util
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


def suite(folder, pattern="test*.py"):
    return [PY, "-m", "unittest", "discover", "-s", folder, "-p", pattern, "-q"]


def jobs():
    found = {f"lab {path.stem}": suite("training_lab/tests", path.name)
             for path in sorted((ROOT / "training_lab/tests").glob("test_*.py"))}
    found["codejudge"] = suite("CodeJudge/tests")
    found["knowledge"] = suite("backend/knowledge_base/tests")
    found["vault"] = suite("tests")
    if importlib.util.find_spec("numpy"): found["teacher feedback"] = [PY, "-m", "unittest", "-q", "teacher_model.harness.test_feedback"]
    else: print("skip teacher feedback (needs NumPy)")
    if (ROOT / "build/CTestTestfile.cmake").exists():
        # The lab suite is already split up above, so CTest does not repeat it.
        found["native"] = ["ctest", "--test-dir", "build", "--output-on-failure", "-E", "^training-lab-contracts$"]
    if "--desktop" in sys.argv: found["desktop app"] = [PY, "tests/desktop_test.py", "build"]
    return dict(sorted(found.items(), key=lambda item: item[0] != "desktop app"))  # The longest check starts first.


def run(item):
    name, command = item
    start = time.monotonic()
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT), str(ROOT / "CodeJudge/src")])}
    try:
        done = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)
        code, output = done.returncode, done.stdout + done.stderr
    except subprocess.TimeoutExpired:
        code, output = 1, "Stopped after 600 seconds."
    print(f"{'ok  ' if code == 0 else 'FAIL'} {name} ({time.monotonic() - start:.1f}s)", flush=True)
    if code:
        print("\n".join(output.splitlines()[-25:]), flush=True)
    return code == 0


def main():
    work = list(jobs().items())
    with ThreadPoolExecutor(max(2, (os.cpu_count() or 4) // 2)) as pool:
        passed = list(pool.map(run, work))
    print(f"{sum(passed)}/{len(passed)} groups passed")
    return 0 if all(passed) else 1


if __name__ == "__main__":
    raise SystemExit(main())
