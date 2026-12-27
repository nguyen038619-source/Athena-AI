"""Export a standard GGUF adapter and evaluate free generation."""
import sys, json, hashlib
import gguf
import numpy as np
from llama_cpp import Llama
from training_lab.data_science import recommend, practice_plans, score_plans, plan_prompt, check_choices
from training_lab.contracts import loads
from training_lab.formatting import unfence
from ..plans import chat
from ..teacher import SHA

def export(path,kind='coding'):
    d=np.load(ROOT/(kind+'.npz'),allow_pickle=False)
    a=d['A']
    b=np.zeros((152064,len(a)),dtype='f')
    b[d['vocab']]=d['B']
    w=gguf.GGUFWriter(str(path),'qwen2')
    w.add_type('adapter')
    w.add_string('adapter.type','lora')
    w.add_float32('adapter.lora.alpha',float(len(a)))
    w.add_tensor('output.weight.lora_a',a)
    w.add_tensor('output.weight.lora_b',b)
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()


from .repair import ROOT
from .curriculum import DEV,NAMES,exercise
from .check import score

def generate(m,p):
    ids=m.tokenize(chat(p).encode(),special=True)
    if len(ids)>384: raise ValueError('budget')
    return m(ids,temperature=0,repeat_penalty=1.0,max_tokens=64,stop=['<|im_end|>'])['choices'][0]['text'].strip()

def main(path,mode):
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA: raise ValueError('Wrong base')
    adapter=None
    if mode!='base':
        kind='contrast' if mode in ('contrast','ask') else 'coding'
        adapter=str(ROOT/(kind+'.gguf'))
        export(adapter,kind)
    m=Llama(model_path=path,n_ctx=512,n_threads=8,n_threads_batch=10,lora_path=adapter,verbose=False)
    if mode=='ask':
        print(generate(m,sys.argv[3]))
        return
    if mode not in ('base','candidate','contrast'): raise ValueError('mode')
    results=[]
    for i,task in enumerate(DEV):
        q=exercise(task,NAMES[0])['prompt']
        r=score(i,generate(m,q))
        results.append(dict(task=task[0],**r))
        print(i,r['passed'],flush=True)
        report=dict(accepted=sum(x['accepted'] for x in results),cases=sum(x['passed'] for x in results),rows=results)
        (ROOT/(mode+'.json')).write_text(json.dumps(report,indent=2))
    print(report['accepted'],report['cases'])

if __name__=='__main__': main(*sys.argv[1:3])

