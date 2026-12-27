"""Inspect goal routing on examples outside lessons()."""
from .session import teacher,decide,ROOT
from .policy import SKILLS
from ..teacher import SHA
import sys,json,hashlib,tempfile
from pathlib import Path
TEST=[('Help my model calculate the norm of a gradient vector','gradients'),
      ('My student needs to implement regression loss in Python','errors'),
      ('Improve accuracy scoring for binary classifiers','classification'),
      ('Teach summary statistics for numeric arrays','statistics'),
      ('Give equal time to every supported subject','balanced'),
      ('Compose a poem about the sea','unsupported')]
def main(path):
    with open(path,'rb') as f:
        assert hashlib.file_digest(f,'sha256').hexdigest()==SHA
    with tempfile.TemporaryDirectory() as tmp:
        model=teacher(path,Path(tmp))
        try:
            counts={k:[0,3] for k in SKILLS}
            report=[]
            for goal,target in TEST:
                result=decide(model,goal,counts)
                report.append(dict(goal=goal,target=target,result=result))
                print(target,result['focus'],flush=True)
            (ROOT/'routing.json').write_text(json.dumps(report,indent=2))
        finally: model.close()
if __name__=='__main__': main(sys.argv[1])

