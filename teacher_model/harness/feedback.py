"""Learn whether the user delegates topic selection to measured pass rates."""
from pathlib import Path
import sys,hashlib
from fractions import Fraction
import numpy as np
from .policy import SKILLS
ROOT=Path(__file__).parent
PREFIX=[4913,17414,3252]

def fit(base,original,extra):
    import gguf
    from ..teacher import SHA
    with open(base,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA: raise ValueError('Wrong base')
    states=[]
    for name,n in [(original,48),(extra,96)]:
        with np.load(name) as d:
            starts=np.where(d['Y']==4913)[0]
            assert len(starts)==n and all(list(d['Y'][i:i+3])==PREFIX for i in starts)
            states.append(d['X'][starts+3])
    labels=np.r_[np.zeros(36),np.ones(12),np.zeros(60),np.ones(36)]
    with np.load(ROOT/'policy_v2.npz') as d:
        pool=np.setdiff1d(np.arange(151000),d['vocab'])
    ids=np.random.default_rng(10).choice(pool,4096,replace=False)
    output=next(t for t in gguf.GGUFReader(base).tensors if t.name=='output.weight')
    features=np.vstack(states)@gguf.dequantize(output.data[ids],output.tensor_type).T
    mean=features.mean(0)
    x=features-mean
    kernel=x@x.T
    ridge=.05*np.trace(kernel)/len(x)
    w=x.T@np.linalg.solve(kernel+ridge*np.eye(len(x)),labels-labels.mean())
    np.savez_compressed(ROOT/'feedback.npz',ids=ids,w=w,offset=labels.mean()-mean@w)
    print('Training correct',int(((x@w+labels.mean()>.5)==labels).sum()),len(labels))

class Detector:
    def __init__(self):
        with np.load(ROOT/'feedback.npz') as d:
            self.ids,self.w,self.offset=d['ids'],d['w'],float(d['offset'])
        self.score=None
    def __call__(self,tokens,scores):
        if list(tokens[-3:])==PREFIX and self.score is None:
            self.score=float(scores[self.ids]@self.w+self.offset)
        return scores

def resolve(choice,counts,score):
    if score is None or not np.isfinite(score): raise ValueError('MISSING_FEEDBACK_SIGNAL')
    if score<=.5 or choice['focus']=='unsupported': return choice
    ratios={k:Fraction(a,b) for k,(a,b) in counts.items() if k in SKILLS and b>0}
    if not ratios: raise ValueError('NO_MEASURED_SKILLS')
    low=min(ratios.values())
    weakest=[k for k,r in ratios.items() if r==low]
    focus='balanced' if len(weakest)==len(SKILLS) else min(weakest)
    return dict(choice,focus=focus)

if __name__=='__main__': fit(*sys.argv[1:])

