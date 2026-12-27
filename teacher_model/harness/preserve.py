"""Matched student continuation with a protected-skill penalty."""
from pathlib import Path
import hashlib,sys,json,shutil
import numpy as np
from .student import train,evaluate,TRAIN,group,export
from ..compiler import SHA

def fit(d,folder,plan,protected):
    hp=plan['hyperparameters']
    x=d['X'].astype('f')
    with np.load(folder/'guided.npz') as old:
        assert np.array_equal(old['vocab'],d['vocab'])
        oa,ob=old['A'],old['B']
    z=x@d['W'].T+(x@oa.T)@ob.T
    y=(d['Y'][:,None]==d['vocab']).astype('f')
    skills={task:group(i) for i,(task,_) in enumerate(TRAIN)}
    weights=np.array([3 if skills[t] in plan['skill_ids'] else 1 for t in d['tasks']],float)
    keep=np.array([skills[t]==protected for t in d['tasks']])
    def softmax(s):
        p=np.exp(s-s.max(1,keepdims=True))
        return p/p.sum(1,keepdims=True)
    original=softmax(z)
    rng=np.random.default_rng(4245)
    a=rng.normal(0,.003,(hp['rank'],x.shape[1])).astype('f')
    b=np.zeros((z.shape[1],hp['rank']),'f')
    m=[np.zeros_like(p) for p in (a,b)]
    v=[np.zeros_like(p) for p in (a,b)]
    log=[]
    for step in range(1,hp['steps']+1):
        idx=rng.choice(len(x),64,p=weights/weights.sum())
        u=x[idx];h=u@a.T
        p=softmax(z[idx]+h@b.T)
        g=((p-y[idx])+4*keep[idx,None]*(p-original[idx]))/len(idx)
        for j,grad in enumerate([(g@b).T@u,g.T@h]):
            m[j]=.9*m[j]+.1*grad
            v[j]=.999*v[j]+.001*grad**2
            (a,b)[j][:]-=hp['learning_rate']*(m[j]/(1-.9**step))/(np.sqrt(v[j]/(1-.999**step))+1e-8)
        if step%20==0:
            s=softmax(z+(x@a.T)@b.T)
            log.append(dict(step=step,loss=float(-np.log((s*y).sum(1)+1e-20).mean()),
                        drift=float(np.abs(s[keep]-original[keep]).sum(1).mean()/2)))
            print(log[-1],flush=True)
    arrays=dict(A=np.vstack((oa,a)),B=np.hstack((ob,b)),vocab=d['vocab'])
    np.savez_compressed(folder/'protected.npz',**arrays)
    export(folder/'protected.gguf',arrays)
    return log

def main(path,cache,previous,output):
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA: raise ValueError('Wrong base')
    folder=Path(output);folder.mkdir(exist_ok=False)
    prev=Path(previous)
    plan=json.loads((prev/'report.json').read_text())['second_plan']
    assert plan['hyperparameters']==dict(rank=16,steps=160,learning_rate=.001)
    for ext in ('npz','gguf'): shutil.copy(prev/('guided.'+ext),folder)
    with np.load(cache) as d:
        train(d,folder,plan,seed=4245,prior='guided')
        result=dict(plan=plan,protected_skill='classification',curve=fit(d,folder,plan,'classification'))
    for name in ['guided','guided_second','protected']:
        result[name]=evaluate(path,folder,name)
        print(name,result[name],flush=True)
        (folder/'results.json').write_text(json.dumps(result,indent=2))
if __name__=='__main__': main(*sys.argv[1:])

