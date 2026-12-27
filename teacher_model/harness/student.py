"""Frozen 0.5B student plus a trainable output projection."""
import json,hashlib
from pathlib import Path
import numpy as np
import gguf
from llama_cpp import Llama
from ..skills.run import generate
from ..skills.select_answer import parse,matches,testdata
from ..skills.trial import NEW,answers,prompt
from ..skills.curriculum import DEV,TRAIN
from ..skills.check import expected
from .policy import SKILLS

def export(file,d,teacher=False):
    a=d['A']
    b=np.zeros((152064 if teacher else 151936,len(a)),dtype='f')
    b[d['vocab']]=d['B']
    w=gguf.GGUFWriter(str(file),'qwen2')
    w.add_type('adapter')
    w.add_string('adapter.type','lora')
    w.add_float32('adapter.lora.alpha',float(len(a)))
    w.add_tensor('output.weight.lora_a',a)
    w.add_tensor('output.weight.lora_b',b)
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()

def group(i):
    if i in (22,23,24,25,31,35): return 'gradients'
    if i in (7,8,9,10,16,27,29,34): return 'errors'
    if i in (11,12,13,14,28,30): return 'classification'
    return 'statistics'

def train(data,folder,plan,uniform=False,seed=4242,prior=None):
    hp=plan['hyperparameters']
    x=data['X'].astype('f')
    z=x@data['W'].T
    y=(data['Y'][:,None]==data['vocab']).astype('f')
    assert y.sum()==len(y)
    mapping={name:group(i) for i,(name,_) in enumerate(TRAIN)}
    weights=np.array([3 if not uniform and mapping[t] in plan['skill_ids'] else 1 for t in data['tasks']],float)
    rank=hp['rank']
    rng=np.random.default_rng(seed)
    a=rng.normal(0,.003,(rank,x.shape[1])).astype('f')
    b=np.zeros((z.shape[1],rank),'f')
    if prior:
        with np.load(folder/(prior+'.npz'),allow_pickle=False) as old:
            if not np.array_equal(old['vocab'],data['vocab']): raise ValueError('VOCAB_CHANGED')
            # Preserve the first update while adding a fresh low-rank residual.
            z+=(x@old['A'].T)@old['B'].T
            first_a,first_b=old['A'],old['B']
    m=[np.zeros_like(p) for p in (a,b)]
    v=[np.zeros_like(p) for p in (a,b)]
    losses=[]
    for step in range(1,hp['steps']+1):
        idx=rng.choice(len(x),64,p=weights/weights.sum())
        u=x[idx]; h=u@a.T
        s=z[idx]+h@b.T
        p=np.exp(s-s.max(axis=1,keepdims=True))
        p/=p.sum(axis=1,keepdims=True)
        g=(p-y[idx])/len(idx)
        losses.append(float(-np.log((p*y[idx]).sum(axis=1)+1e-20).mean()))
        for j,grad in enumerate([(g@b).T@u,g.T@h]):
            m[j]=.9*m[j]+.1*grad
            v[j]=.999*v[j]+.001*grad**2
            (a,b)[j][:]-=hp['learning_rate']*(m[j]/(1-.9**step))/(np.sqrt(v[j]/(1-.999**step))+1e-8)
    if not np.isfinite(losses).all(): raise ValueError('NONFINITE_LOSS')
    name='uniform' if uniform else 'guided'
    if prior:
        name+='_second'
        a=np.vstack((first_a,a))
        b=np.hstack((first_b,b))
    np.savez_compressed(folder/(name+'.npz'),A=a,B=b,vocab=data['vocab'])
    export(folder/(name+'.gguf'),dict(A=a,B=b,vocab=data['vocab']))
    return dict(parameters=a.size+b.size,first20=float(np.mean(losses[:20])),last20=float(np.mean(losses[-20:])))

def evaluate(path,folder,name,development=False,items=None,label=None):
    model=Llama(model_path=str(path),n_ctx=512,n_threads=8,n_threads_batch=10,
        lora_path=None if name=='base' else str(folder/(name+'.gguf')),verbose=False)
    rows=[]
    titles=[t for t,_ in DEV] if development else NEW
    oracle=expected if development else answers
    skills=[3,0,3,0,2,0,1,1,3,0,2,3] if development else [3,0,3,3,2,1,0,0,3,3,0,2]
    if items is None: items=[(title,SKILLS[skills[i]],lambda row,i=i:oracle(*row)[i]) for i,title in enumerate(titles)]
    for title,skill,want in items:
        raw=generate(model,prompt(title))
        try:
            tree=parse(raw)
            correct=sum(matches(tree,row,want(row)) for row in testdata())
        except (ValueError,SyntaxError,RecursionError): correct=0
        rows.append(dict(task=title,skill=skill,answer=raw,correct=correct,passed=correct==4096))
    model.close()
    counts={k:[sum(r['passed'] for r in rows if r['skill']==k),sum(r['skill']==k for r in rows)] for k in SKILLS}
    (folder/(name+('_'+label if label else '_development' if development else '')+'.json')).write_text(json.dumps(rows,indent=2))
    return dict(tasks=sum(r['passed'] for r in rows),cases=sum(r['correct'] for r in rows),skills=counts)




