"""The real bridge with a stand-in for training: it copies the recorded report in stages. Loads no model."""
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from training_lab import mcp_bridge

WORK = Path(os.environ["ATHENA_TEST_FOLDER"])
STAND_IN = """import json,os,sys,time
report=json.load(open(sys.argv[1])); out=sys.argv[2]; os.makedirs(out); saved={}
def save(*keys):
    saved.update({k:report[k] for k in keys if k in report}); json.dump(saved,open(out+'/tmp','w')); os.replace(out+'/tmp',out+'/report.json')
save('goal'); time.sleep(2.5); save('teacher_choice','plan')
if '--train' in sys.argv:
    time.sleep(2.5); save('base','guided_loss'); time.sleep(2.5); save(*report)
"""


class FakeBridge(mcp_bridge.Bridge):
    def command(self, run_id, goal, extra): return [sys.executable, "-c", STAND_IN, str(mcp_bridge.RECORDED), str(self.runs/run_id), *extra]


teacher, student = (sys.argv[1:]+["", ""])[:2]
mcp_bridge.serve(FakeBridge(teacher or None, student or None, bool(teacher and student), WORK/"runs", WORK/"chats"))
