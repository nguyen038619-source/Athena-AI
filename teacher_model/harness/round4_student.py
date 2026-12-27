"""Select by development only, then evaluate the chosen checkpoint on the existing benchmark."""
from pathlib import Path
import sys,json,hashlib,shutil
import numpy as np
from .student import train,evaluate,export
from ..compiler import SHA
def key(r):
    return (min(v[0]/v[1] for v in r['skills'].values()),r['tasks'],r['cases'])
def main(student,cache,previous,destination):
    with open(student,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA: raise ValueError('Wrong student')
    folder=Path(destination);folder.mkdir(exist_ok=False)
    prior=Path(previous)
    for ext in ('npz','gguf'): shutil.copy(prior/('guided.'+ext),folder)
    report=dict(criteria=['minimum skill pass rate','tasks','inputs'],development={},training={})
    report['development']['guided']=evaluate(student,folder,'guided',True)
    with np.load(cache) as d:
        for seed in [770,771,772]:
            name='mix'+str(seed)
            plan=dict(skill_ids=['gradients','classification'],hyperparameters=dict(rank=32,learning_rate=.00065,steps=400))
            stats=train(d,folder,plan,seed=seed,prior='guided')
            for ext in ('npz','gguf'): (folder/('guided_second.'+ext)).rename(folder/(name+'.'+ext))
            report['training'][name]=dict(seed=seed,plan=plan,stats=stats)
            print(name,stats,flush=True)
            report['development'][name]=evaluate(student,folder,name,True)
            print(name,report['development'][name],flush=True)
    winner=max(report['development'],key=lambda k:key(report['development'][k]))
    report['chosen']=winner
    (folder/'selection.json').write_text(json.dumps(report,indent=2))
    print('Selection locked:',winner,flush=True)
    report['test']=evaluate(student,folder,winner)
    print(report['test'])
    (folder/'report.json').write_text(json.dumps(report,indent=2))
if __name__=='__main__': main(*sys.argv[1:])

