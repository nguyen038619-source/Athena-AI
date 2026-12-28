#!/usr/bin/env python3
"""Click and type through the real desktop app with disposable chats and a stand-in for training. Usage: desktop_test.py BUILD [SCREENSHOT_FOLDER]"""
from concurrent.futures import ThreadPoolExecutor
import contextlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
build = Path(sys.argv[1]).resolve()
app = build/("athena-desktop.app/Contents/MacOS/athena-desktop" if sys.platform == "darwin" else "athena-desktop")
STEPS = """
see What should your model learn next?
see Connect your models
see New
see up from 0
see It does not show that ATHENA beats plain training.
see Your chats will show up here.
wait 600
shot {shots}/1-welcome.ppm
drop {root}/sum.py
wait 300
shot {shots}/1h-file.ppm
click send
see didn't run it
click more
see Delete chat
shot {shots}/1i-menu.ppm
gone ```python
click-text Delete chat
see What should your model learn next?
click nav-runs
see No runs yet
click more
click-text Delete chat
see What should your model learn next?
type show my results
key enter
see ATHENA, round two
see too small to call
wait 400
shot {shots}/2-results.ppm
click title
wide show my results
type def twice(items):
key shift-enter
type     return [x for x in items if x in items]
key enter
see didn't run it
wait 300
shot {shots}/2b-code.ppm
click new
see What should your model learn next?
click-text Check some code
see Paste it here
key search
type zzz
see No chats match.
key escape
key search
type results
gone No chats match.
click-text show my results
see ATHENA, round two
key escape
type what is it bad at?
key enter
see Looked for weak spots
wait 400
shot {shots}/2c-tools.ppm
see Check my code
key new
type Teach it gradients
click send
see Not chosen
drop {root}/notes.txt
see I can check Python files
drop {root}/teacher-7b.gguf
drop {root}/student-0.5b.gguf
see Models connected
wait 300
shot {shots}/3-models.ppm
type Teach it gradients
key enter
see Start training
gone Running
click-text Not now
gone Start training
type my unsent draft
click nav-results
see ATHENA, round two
typed my unsent draft
click new
typed my unsent draft
key select-all
key backspace
type Teach it gradients again
key enter
click-text Start training
see Running
wait 700
shot {shots}/4-running.ppm
key new
drop {root}/teacher-7b.gguf
see Wait for this to finish
click-text Teach it gradients again
see Running
see kept
see undone
see Finished
see ATHENA, best version
see 4 / 12
shot {shots}/5-finished.ppm
type Train it on statistics
key enter
click-text Start training
see Running
click-text Stop
see Stopped
hover-text Check my code
wait 200
shot {shots}/6-hover.ppm
key new
type hello
key enter
see I train a small coding model
click-text hello
click delete-0
see Delete?
click delete-0
see What should your model learn next?
gone Delete?
click toggle
key search
type zzz
see No chats match.
key escape
size 820 640
wait 500
shot {shots}/7-narrow.ppm
gone Runs
wide Test board
shot {shots}/7-narrow.ppm
size 1240 820
wait 300
see Search
"""

PANELS = """
see up from 0
click tab-1
wait 9200
shot {shots}/1b-flow.ppm
click tab-2
wait 10000
shot {shots}/1c-training.ppm
click tab-3
wait 8200
shot {shots}/1d-board.ppm
click tab-4
wait 5600
shot {shots}/1e-skills.ppm
click tab-5
wait 4300
shot {shots}/1f-answers.ppm
click toggle
wait 200
shot {shots}/1g-wide.ppm
click toggle
"""
TEACHER_ONLY = """
see Teacher connected
see Training off
type Teach it gradients
key enter
see also need the student
see Not chosen
"""


@contextlib.contextmanager
def project():
    """A disposable project folder, with a function that plays steps in the real app inside it."""
    with tempfile.TemporaryDirectory(prefix="athena-desktop-") as folder:
        root = Path(folder); (root/"training_lab").mkdir(); shots = root/"shots"; shots.mkdir()
        (root/"training_lab/mcp_bridge.py").write_text("")  # Only marks the folder; the stand-in bridge runs the real code.
        for name in ("teacher-7b.gguf", "student-0.5b.gguf", "notes.txt"): (root/name).write_bytes(b"stand-in")
        (root/"sum.py").write_text("def total(items):\n    result = 0\n    for item in items:\n        result += item\n    return result\n")
        env = dict(os.environ, ATHENA_ROOT=folder, ATHENA_TEST_FOLDER=folder, ATHENA_TEST_BRIDGE=str(ROOT/"tests/fake_bridge.py"), ATHENA_PYTHON=sys.executable)

        def play(steps):
            (root/"steps.txt").write_text(steps.format(root=root, shots=shots), encoding="utf8")
            result = subprocess.run([app, "--self-test", root/"steps.txt"], env=env, capture_output=True, text=True, timeout=180)
            if len(sys.argv) > 2:
                for shot in shots.iterdir(): shutil.copy(shot, sys.argv[2])
            if result.returncode or "Warning" in result.stdout+result.stderr: raise RuntimeError((result.stdout+result.stderr)[-3000:])
            print(result.stdout.strip().splitlines()[-1], flush=True)
        yield root, play


def chats():
    with project() as (root, play):
        play(STEPS)
        play("see Models connected\nclick-text Check my code\nsee Paste it here\nhover-text Check my code\nclick-text Check my code\n")
        assert json.loads((root/".athena/app.json").read_text())["student"].endswith("0.5b.gguf")
        assert len(list((root/"chats").glob("*.json"))) == 5 and len(list((root/"runs").glob("*.log"))) == 2


def panels():
    with project() as (_, play): play(PANELS)


def teacher_only():
    with project() as (root, play):
        (root/"qwen2.5-coder-7b-instruct-q4_k_m.gguf").write_bytes(b"stand-in")  # Where get-teacher saves it.
        play(TEACHER_ONLY)


with ThreadPoolExecutor() as pool:
    for job in [pool.submit(part) for part in (panels, chats, teacher_only)]: job.result()
print("Panels, chats, search, model choice, code check, training approval, stop, restart and teacher-only use all worked in the desktop app.")
