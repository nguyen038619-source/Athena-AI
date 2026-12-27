"""Separate evaluation after the two candidate fits."""
from .replay_fit import choose,export,ROOT,SHA
from llama_cpp import Llama
from pathlib import Path
import sys,json,hashlib,tempfile
import numpy as np

def cases():
    labels=['gradient descent','prediction errors','classification accuracy','statistics']
    for i,keep in enumerate(labels):
        for j,learn in enumerate(labels):
            if i==j: continue
            yield f'Train on {learn} and make sure our {keep} performance does not drop.','ABCD'[i]
            yield f'{keep.capitalize()} should stay intact as we get better at {learn}.','ABCD'[i]
        yield f'Could we study {keep} next?','E'
def main(path):
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA: raise ValueError('Wrong teacher')
    results={}
    with tempfile.TemporaryDirectory() as tmp:
        for k in ['base','replay_first','replay']:
            adapter=None
            if k!='base':
                adapter=str(Path(tmp)/(k+'.gguf'))
                with np.load(ROOT/(k+'.npz')) as d: export(adapter,d,True)
            model=Llama(model_path=path,lora_path=adapter,n_ctx=512,n_threads=10,n_threads_batch=12,verbose=False)
            rows=[dict(goal=q,label=y,choice=choose(model,q)) for q,y in cases()]
            model.close()
            results[k]=dict(rows=rows,correct=sum(r['label']==r['choice'] for r in rows))
            print(k,results[k]['correct'],flush=True)
    (ROOT/'replay_audit.json').write_text(json.dumps(results,indent=2))
if __name__=='__main__': main(sys.argv[1])

