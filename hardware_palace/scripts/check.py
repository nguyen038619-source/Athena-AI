"""Repeatable native build and hardware tests. No downloads or installations."""
import argparse
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument("--standalone", action="store_true")
p.add_argument("--build-dir", type=Path)
args = p.parse_args()
source = ROOT if args.standalone else ROOT.parent
build = (args.build_dir or (ROOT / "build" if args.standalone else ROOT.parent / "build")).resolve()


def run(arguments):
    result = subprocess.run([str(a) for a in arguments], capture_output=True, text=True, timeout=180)
    print("$ " + " ".join(str(a) for a in arguments[:5]))
    print("\n".join((result.stdout+result.stderr).splitlines()[-20:]))
    if result.returncode:
        raise SystemExit(result.returncode)


run(["cmake", "-S", source, "-B", build, "-DCMAKE_BUILD_TYPE=Release"])
targets = ["athena-hardware", "hardware-palace-tests"] + ([] if args.standalone else ["athena-cli"])
run(["cmake", "--build", build, "--target", *targets, "-j", "4"])
run(["ctest", "--test-dir", build, "-R", "^hardware-palace-", "--output-on-failure"])
