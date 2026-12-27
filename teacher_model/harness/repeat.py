"""Repeat a saved bounded plan with two more initializations."""
import sys,json,tempfile,hashlib
from pathlib import Path
import numpy as np
from .student import evaluate,train
from .session import plan,STUDENT
from .cache import collect
from .mine import mine

def main(student,folder):
    folder=Path(folder)
    with open(student,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=STUDENT: raise ValueError('WRONG_STUDENT')
    report=json.loads((folder/'report.json').read_text())
    checked=plan(report['teacher_choice'])
    results=[{k:report[k] for k in ('seed','guided','uniform')}]
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        collect(student,root/'raw.npz')
        mine(student,root/'raw.npz',root/'train.npz')
        with np.load(root/'train.npz') as d:
            for seed in (4243,4244):
                row=dict(seed=seed)
                for mode in ('guided','uniform'):
                    train(d,root,checked,mode=='uniform',seed)
                    row[mode]=evaluate(student,root,mode)
                    row[mode]['answers']=json.loads((root/(mode+'.json')).read_text())
                    print(seed,mode,row[mode]['tasks'],flush=True)
                results.append(row)
    (folder/'replications.json').write_text(json.dumps(results,indent=2))
if __name__=='__main__': main(*sys.argv[1:])

