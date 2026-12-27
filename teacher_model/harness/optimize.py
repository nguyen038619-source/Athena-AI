"""Fit one low-rank output update on cached hidden states. The transformer stays frozen."""
import numpy as np

MAX_RANK=64

def softmax(s):
    p=np.exp(s-s.max(axis=1,keepdims=True))
    return p/p.sum(axis=1,keepdims=True)

def compress(a,b,limit=MAX_RANK):
    """Closest update of a lower rank, so later rounds can't grow the adapter without end."""
    if len(a)<=limit: return a,b
    qb,rb=np.linalg.qr(b); qa,ra=np.linalg.qr(a.T)
    u,s,v=np.linalg.svd(rb@ra.T)
    root=np.sqrt(s[:limit])
    return (root[:,None]*(v[:limit]@qa.T)).astype('f'),((qb@u[:,:limit])*root).astype('f')

def objective(x,y,start,keep,a,b,strength):
    """Per-row loss: the right token, plus drift from the parent on protected skills. Also the gradient at the logits."""
    p=softmax(start+(x@a.T)@b.T)
    rows=np.arange(len(y))
    loss=-np.log(p[rows,y]+1e-20)
    grad=p.copy(); grad[rows,y]-=1
    if keep.any():
        old=softmax(start[keep]); new=p[keep]
        loss[keep]+=strength*(old*(np.log(old+1e-20)-np.log(new+1e-20))).sum(axis=1)
        grad[keep]+=strength*(new-old)
    return loss,grad

def fit(x,y,w,train,weights,keep,choice,seed,prior=None,strength=4.,every=20,patience=4,batch=64):
    """Adam with clipped gradients. Stops when held-out loss stops falling and returns the best step, not the last."""
    x,w,rng=x.astype('f'),w.astype('f'),np.random.default_rng(seed)
    rank=choice['rank']
    a,b=rng.normal(0,.003,(rank,x.shape[1])).astype('f'),np.zeros((len(w),rank),'f')
    def start(ids):  # The parent's logits. Computed as needed: the whole table wouldn't fit in memory.
        z=x[ids]@w.T
        return z if prior is None else z+(x[ids]@prior[0].T)@prior[1].T
    fitted,held=np.flatnonzero(train),np.flatnonzero(~train)
    def held_loss():
        parts=[objective(x[i],y[i],start(i),keep[i],a,b,strength)[0]*weights[i] for i in np.array_split(held,max(1,len(held)//512))]
        return float(sum(p.sum() for p in parts)/weights[held].sum())
    chance=weights[fitted]/weights[fitted].sum()
    m,v=[np.zeros_like(p) for p in (a,b)],[np.zeros_like(p) for p in (a,b)]
    first=lowest=held_loss()
    kept,best,losses=(a.copy(),b.copy()),0,[]
    for step in range(1,choice['steps']+1):
        ids=rng.choice(fitted,batch,p=chance)
        u=x[ids]
        loss,g=objective(u,y[ids],start(ids),keep[ids],a,b,strength)
        losses.append(float(loss.mean()))
        if not np.isfinite(losses[-1]): raise ValueError('NONFINITE_LOSS')
        g/=len(ids)
        grads=[(g@b).T@u,g.T@(u@a.T)]
        norm=float(np.sqrt(sum((d**2).sum() for d in grads)))
        for j,grad in enumerate(grads):
            grad=grad*min(1.,1/(norm+1e-12))
            m[j]=.9*m[j]+.1*grad
            v[j]=.999*v[j]+.001*grad**2
            (a,b)[j][:]-=choice['rate']*(m[j]/(1-.9**step))/(np.sqrt(v[j]/(1-.999**step))+1e-8)
        if step%every==0 or step==choice['steps']:
            now=held_loss()
            if now<lowest: lowest,best,kept=now,step,(a.copy(),b.copy())
            elif step-best>=every*patience: break
    if not best: raise ValueError('NO_HELD_OUT_PROGRESS')
    a,b=kept
    if prior is not None: a,b=compress(np.vstack((prior[0],a)),np.hstack((prior[1],b)))
    return a,b,dict(parameters=int(a.size+b.size),first20=float(np.mean(losses[:20])),last20=float(np.mean(losses[-20:])),
                    held_before=first,held_after=lowest,steps_run=len(losses),best_step=best)
