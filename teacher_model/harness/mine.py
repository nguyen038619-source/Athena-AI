"""Hard negatives from the frozen output head on training prefixes only."""
import sys,hashlib
import numpy as np
import gguf
from ..compiler import SHA

def mine(path,cache,dest):
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA: raise ValueError('Wrong model')
    d=np.load(cache)
    x=d['X'][d['train']]
    t=next(t for t in gguf.GGUFReader(path).tensors if t.name=='output.weight')
    values=np.full((len(x),8),-np.inf,dtype='f')
    indices=np.zeros(values.shape,dtype=int)
    for start in range(0,len(t.data),2048):
        w=gguf.dequantize(t.data[start:start+2048],t.tensor_type)
        logits=x@w.T
        joined=np.hstack([values,logits])
        ids=np.argpartition(joined,-8,axis=1)[:,-8:]
        values=np.take_along_axis(joined,ids,axis=1)
        indices=np.where(ids<8,np.take_along_axis(indices,ids%8,axis=1),start+ids-8)
    counts=np.bincount(indices.ravel())
    vocab=np.union1d(d['vocab'],np.flatnonzero(counts>=3))
    w=gguf.dequantize(t.data[vocab],t.tensor_type)
    np.savez(dest,tasks=d['tasks'],X=d['X'],Y=d['Y'],train=d['train'],W=w,vocab=vocab)
    print(len(vocab),file=sys.stderr)
if __name__=='__main__': mine(*sys.argv[1:])



