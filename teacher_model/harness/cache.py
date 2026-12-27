"""Collect assistant-token supervision from the frozen Q4_K_M model."""
import hashlib, sys, json
from pathlib import Path
import numpy as np
import gguf
from llama_cpp import Llama, LLAMA_POOLING_TYPE_NONE
from ..skills.curriculum import rows as practice_plans
from ..compiler import SHA

def chat(prompt):
    return '<|im_start|>user\n'+prompt+'<|im_end|>\n<|im_start|>assistant\n'

def collect(path,dest,plans=None,wrong_starts=()):
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA:
            raise ValueError("Wrong model")
    m=Llama(model_path=path,n_ctx=1024,n_batch=1024,n_ubatch=1024,n_threads_batch=12,
            embedding=True,pooling_type=LLAMA_POOLING_TYPE_NONE,verbose=False)
    X=[]; Y=[]; train=[]; tasks=[]
    for r in practice_plans() if plans is None else plans:
        if r['split'] == 'development': continue
        p=chat(r['prompt'])
        full=p+r['answer']+'<|im_end|>'
        ids=m.tokenize(full.encode(),special=True)
        start=len(m.tokenize(p.encode(),special=True))
        # Use special chat tokens directly, with embeddings at every position.
        m.reset()
        m._ctx.kv_cache_clear()
        m._batch.set_batch(ids,n_past=0,logits_all=True)
        m._ctx.decode(m._batch)
        import llama_cpp
        ptr=llama_cpp.llama_get_embeddings(m._ctx.ctx)
        h=np.ctypeslib.as_array(ptr,shape=(len(ids),896)).copy()
        tasks.extend([r['task']]*(len(ids)-start)); X.extend(h[start-1:-1]); Y.extend(ids[start:])
        train.extend([r['split']=='train']*(len(ids)-start))
        if len(Y)//500 != (len(Y)-len(ids)+start)//500: print(len(Y),flush=True,file=sys.stderr)
    t=next(t for t in gguf.GGUFReader(path).tensors if t.name=='output.weight')
    vocab=np.unique(np.asarray(Y)[train])
    # Also let training push down common wrong starts that no answer contains.
    if wrong_starts: vocab=np.union1d(vocab,[i for text in wrong_starts for i in m.tokenize(text.encode(),add_bos=False)])
    W=gguf.dequantize(t.data[vocab],t.tensor_type)
    np.savez(dest,tasks=tasks,X=X,Y=Y,train=train,W=W,vocab=vocab)

if __name__=='__main__' and sys.argv[1]=='collect':
    collect(sys.argv[2],sys.argv[3])




