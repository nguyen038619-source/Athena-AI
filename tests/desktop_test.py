#!/usr/bin/env python3
"""Click and type through the real desktop app with disposable chats and a stand-in for training. Usage: desktop_test.py BUILD [SCREENSHOT_FOLDER]"""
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
see New chat
see athena round two
see It does not show that ATHENA beats plain training.
see Your chats will show up here.
wait 600
shot {shots}/1-welcome.ppm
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
click-text New chat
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
see Check my code
key new
type Teach it gradients
click send
see Not chosen
drop {root}/notes.txt
see That isn't a model file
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
type Teach it gradients again
key enter
click-text Start training
see Running
wait 700
shot {shots}/4-running.ppm
see Finished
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
"""

with tempfile.TemporaryDirectory(prefix="athena-desktop-") as folder:
    root = Path(folder); (root/"training_lab").mkdir(); shots = root/"shots"; shots.mkdir()
    (root/"training_lab/mcp_bridge.py").write_text("")  # Only marks the folder; the stand-in bridge runs the real code.
    for name in ("teacher-7b.gguf", "student-0.5b.gguf", "notes.txt"): (root/name).write_bytes(b"stand-in")
    env = dict(os.environ, ATHENA_ROOT=folder, ATHENA_TEST_FOLDER=folder, ATHENA_TEST_BRIDGE=str(ROOT/"tests/fake_bridge.py"), ATHENA_PYTHON=sys.executable)

    def play(steps):
        (root/"steps.txt").write_text(steps.format(root=root, shots=shots), encoding="utf8")
        result = subprocess.run([app, "--self-test", root/"steps.txt"], env=env, capture_output=True, text=True, timeout=120)
        if len(sys.argv) > 2:
            for shot in shots.iterdir(): shutil.copy(shot, sys.argv[2])
        if result.returncode or "Warning" in result.stdout+result.stderr: raise SystemExit((result.stdout+result.stderr)[-3000:])
        print(result.stdout.strip().splitlines()[-1])

    play(STEPS)
    play("see Models connected\nclick-text Check my code\nsee Paste it here\nhover-text Check my code\nclick-text Check my code\n")
    assert json.loads((root/".athena/app.json").read_text())["student"].endswith("0.5b.gguf")
    assert len(list((root/"chats").glob("*.json"))) == 3 and len(list((root/"runs").glob("*.log"))) == 2
    print("Chats, search, model choice, code check, training approval, stop and restart all worked in the desktop app.")
