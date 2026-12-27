"""Low-rank output updates, frozen transformer. Adam on cached hidden states."""
import json, sys
import numpy as np
from .teacher import ROOT

def fit(path,kind):
    data=np.load(path,allow_pickle=False)
    x=data['X'].astype('f')
    train=data['train']
    base=x@data['W'].T
    decision=kind=='decision'
    vocab=np.arange(3) if decision else data['vocab']
    labels=data['y'] if decision else data['Y']
    y=(labels[:,None]==vocab).astype('f')
    rank=2 if decision else 16
    rng=np.random.default_rng(42)
    A=rng.normal(0,.003,(rank,x.shape[1])).astype('f')
    B=np.zeros((len(vocab),rank),'f')
    params=[A,B]
    m=[np.zeros_like(p) for p in params]
    v=[np.zeros_like(p) for p in params]
    def metrics(mask):
        z=(base[mask]+(x[mask]@A.T)@B.T).astype(float)
        z-=z.max(axis=1,keepdims=True)
        logp=z-np.log(np.exp(z).sum(axis=1,keepdims=True))
        known=y[mask].sum(axis=1)>0
        return dict(count=len(z),in_vocabulary=int(known.sum()),
                    correct=int((vocab[z.argmax(axis=1)]==labels[mask]).sum()),
                    restricted_nll=float(-(logp*y[mask]).sum()/known.sum()))
    report=dict(rank=rank,parameters=A.size+B.size,classes=len(vocab),
                before_train=metrics(train),before_dev=metrics(~train))
    step=0
    for epoch in range(180 if decision else 8):
        order=rng.permutation(np.flatnonzero(train))
        for i in range(0,len(order),64):
            idx=order[i:i+64]
            h=x[idx]@A.T
            z=base[idx]+h@B.T
            p=np.exp(z-z.max(axis=1,keepdims=True))
            g=(p/p.sum(axis=1,keepdims=True)-y[idx])/len(idx)
            step+=1
            for j,grad in enumerate([(g@B).T@x[idx],g.T@h]):
                m[j]=.9*m[j]+.1*grad
                v[j]=.999*v[j]+.001*grad**2
                params[j]-=.003*(m[j]/(1-.9**step))/(np.sqrt(v[j]/(1-.999**step))+1e-8)
    report.update(steps=step,after_train=metrics(train),after_dev=metrics(~train))
    np.savez_compressed(ROOT/(kind+'.npz'),A=A,B=B,vocab=vocab)
    (ROOT/(kind+'_metrics.json')).write_text(json.dumps(report,indent=2))
    print(report)

if __name__=='__main__':
    fit(sys.argv[1],sys.argv[2])


