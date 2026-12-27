"""Refit on all 648 cases and compare the frozen 7B with the prior and new adapters."""
import sys,json,tempfile,hashlib
from pathlib import Path
import numpy as np
from llama_cpp import Llama
from .replay_fit import ROOT,fit,choose,export,SHA
from .round4_data import more,final_cases
from .retention_data import question,examples,paired,varied
def main(path,old,new,folder):
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA: raise ValueError('Wrong teacher')
    out=Path(folder);out.mkdir(exist_ok=False)
    training=[r['prompt'] for r in [*examples(),*paired(),*varied(),*more()]]
    tests=list(final_cases())
    assert len(training)==648 and len(tests)==48
    assert not set(training).intersection(question(q) for q,_ in tests)
    print(len(set(training)),'distinct training prompts',flush=True)
    with np.load(old) as a,np.load(new) as b,tempfile.TemporaryDirectory() as tmp:
        assert np.array_equal(a['vocab'],b['vocab']) and np.allclose(a['W'],b['W'])
        combined=Path(tmp)/'combined.npz'
        np.savez(combined,X=np.vstack((a['X'],b['X'])),Y=np.r_[a['Y'],b['Y']],W=a['W'],vocab=a['vocab'])
        fit(combined,'round4',480)
    results={}
    for name in ('base','replay','round4'):
        adapter=None
        if name!='base':
            adapter=str(out/(name+'.gguf'))
            with np.load(ROOT/(name+'.npz')) as d: export(adapter,d,True)
        m=Llama(model_path=path,lora_path=adapter,n_ctx=512,n_threads=10,n_threads_batch=12,verbose=False)
        rows=[dict(goal=q,target=t,prediction=choose(m,q)) for q,t in tests]
        m.close()
        results[name]=dict(correct=sum(r['target']==r['prediction'] for r in rows),rows=rows)
        print(name,results[name]['correct'],'/ 48',flush=True)
        (out/'evaluation.json').write_text(json.dumps(results,indent=2))
if __name__=='__main__': main(*sys.argv[1:])

