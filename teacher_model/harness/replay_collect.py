"""Collect assistant-token supervision from the frozen Q4_K_M model."""
import hashlib, sys, json
from pathlib import Path
import numpy as np
import gguf
from llama_cpp import Llama, LLAMA_POOLING_TYPE_NONE
from .retention_data import examples,paired,varied
def practice_plans():
    yield from examples()
    yield from paired()
    yield from varied()

from ..teacher import SHA, ROOT

def chat(prompt):
    return '<|im_start|>user\n'+prompt+'<|im_end|>\n<|im_start|>assistant\n'

def collect(path,dest):
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA:
            raise ValueError("Wrong model")
    m=Llama(model_path=path,n_ctx=1024,n_batch=1024,n_ubatch=1024,n_threads_batch=12,
            embedding=True,pooling_type=LLAMA_POOLING_TYPE_NONE,verbose=False)
    X=[]; Y=[]; train=[]; prev=[]
    for r in practice_plans():
        if r['split'] not in ('train','development'): continue
        p=chat(r['prompt'])
        full=p+r['answer']+'<|im_end|>'
        ids=m.tokenize(full.encode(),special=True)
        start=len(m.tokenize(p.encode(),special=True))
        # Use special chat tokens directly, with embeddings at every position.
        shared=0
        while shared<min(len(prev),start-1) and prev[shared]==ids[shared]: shared+=1
        if not shared or not m._ctx.kv_cache_seq_rm(0,shared,-1):
            m._ctx.kv_cache_clear()
            shared=0
        prev=ids
        ids=ids[shared:]
        start-=shared
        m._batch.set_batch(ids,n_past=shared,logits_all=True)
        m._ctx.decode(m._batch)
        import llama_cpp
        ptr=llama_cpp.llama_get_embeddings(m._ctx.ctx)
        h=np.ctypeslib.as_array(ptr,shape=(len(ids),3584)).copy()
        X.extend(h[start-1:-1]); Y.extend(ids[start:])
        train.extend([r['split']=='train']*(len(ids)-start))
        if len(Y)%32==0: print("Lessons encoded",len(Y)//2,flush=True)
    t=next(t for t in gguf.GGUFReader(path).tensors if t.name=='output.weight')
    vocab=np.unique(np.asarray(Y)[train])
    W=gguf.dequantize(t.data[vocab],t.tensor_type)
    np.savez(dest,X=X,Y=Y,train=train,W=W,vocab=vocab)

if __name__=='__main__' and sys.argv[1]=='collect':
    collect(sys.argv[2],sys.argv[3])








