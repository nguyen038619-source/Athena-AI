"""Fit only first letter logits, with a rank-four Adam update."""
import hashlib,json,sys
import numpy as np
from llama_cpp import Llama,LlamaGrammar
from ..teacher import SHA
from ..plans import chat
from .session import ROOT
from .student import export
from .retention_data import probes,question
def fit(cache,stem="replay",updates=320):
    with np.load(cache) as d:
        x=d['X'][::2].astype('f')
        assert len(x) in (96,192,312,648) and np.all(d['Y'][1::2]==151645)
        v=d['vocab'][:-1]
        assert list(v)==[32,33,34,35,36]
        y=(d['Y'][::2,None]==v).astype('f')
        base=x@d['W'][:-1].T
    rng=np.random.default_rng(88)
    a=rng.normal(0,.003,(4,x.shape[1])).astype('f')
    b=np.zeros((5,4),'f')
    m=[np.zeros_like(p) for p in (a,b)]
    u=[np.zeros_like(p) for p in (a,b)]
    curve=[]
    for step in range(updates+1):
        h=x@a.T
        s=base+h@b.T
        p=np.exp(s-s.max(1,keepdims=True)); p/=p.sum(1,keepdims=True)
        loss=float(-np.log((y*p).sum(1)+1e-20).mean())
        row=dict(step=step,loss=loss,correct=int((p.argmax(1)==y.argmax(1)).sum()))
        curve.append(row)
        if step%20==0: print(row,flush=True)
        if step==updates: break
        g=(p-y)/len(x)
        for j,grad in enumerate([(g@b).T@x,g.T@h]):
            m[j]=.9*m[j]+.1*grad
            u[j]=.999*u[j]+.001*grad**2
            (a,b)[j][:]-=.001*(m[j]/(1-.9**(step+1)))/(np.sqrt(u[j]/(1-.999**(step+1)))+1e-8)
    np.savez_compressed(ROOT/(stem+'.npz'),A=a,B=b,vocab=v)
    (ROOT/(stem+'_curve.json')).write_text(json.dumps(curve,indent=2))
def choose(m,goal):
    ids=m.tokenize(chat(question(goal)).encode(),special=True)
    return m(ids,grammar=LlamaGrammar.from_string('root ::= [ABCDE]',verbose=False),max_tokens=1,temperature=0,repeat_penalty=1.)['choices'][0]['text']
def evaluate(path,folder):
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA: raise ValueError('Wrong teacher')
    adapter=folder/'replay.gguf'
    with np.load(ROOT/'replay.npz') as d: export(adapter,d,True)
    report={}
    for mode in ('base','trained'):
        m=Llama(model_path=path,lora_path=str(adapter) if mode=='trained' else None,n_ctx=512,n_threads=10,n_threads_batch=12,verbose=False)
        rows=[dict(goal=q,label=y,choice=choose(m,q)) for q,y in probes()]
        goal='Improve gradient calculations without losing classification skills.'
        report[mode]=dict(rows=rows,correct=sum(r['label']==r['choice'] for r in rows),goal=goal,choice=choose(m,goal))
        m.close()
        print(mode,report[mode]['correct'],'/16, action',report[mode]['choice'],flush=True)
    (folder/'teacher.json').write_text(json.dumps(report,indent=2))
if __name__=='__main__':
    from pathlib import Path
    folder=Path(sys.argv[3]);folder.mkdir(exist_ok=True)
    fit(sys.argv[2]);evaluate(sys.argv[1],folder)




