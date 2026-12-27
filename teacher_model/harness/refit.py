"""Rebuild the policy using both lesson sets with the same trainer and rank."""
import tempfile,sys
from pathlib import Path
import numpy as np
from ..skills.mine import mine
from .fit import fit
from .policy import lessons
from .curriculum_v2 import extra
def main(path,original,additional):
    with np.load(original) as a,np.load(additional) as b,tempfile.TemporaryDirectory() as tmp:
        x,y,t=[np.concatenate([a[k],b[k]]) for k in ('X','Y','train')]
        if not t.all() or not np.isfinite(x).all() or x.shape!=(len(y),3584): raise ValueError('invalid training data')
        print(len(list(lessons())),len(list(extra())),len(y),flush=True)
        first=Path(tmp)/'combined.npz'
        hard=Path(tmp)/'hard.npz'
        np.savez(first,X=x,Y=y,train=t,vocab=np.unique(y))
        mine(path,first,hard)
        fit(hard,'policy_v2')
if __name__=='__main__': main(*sys.argv[1:])

