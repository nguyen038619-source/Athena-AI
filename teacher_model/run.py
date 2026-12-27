"""Export a standard GGUF adapter and evaluate free generation."""
import sys, json, hashlib
import gguf
import numpy as np
from llama_cpp import Llama
from training_lab.data_science import recommend, practice_plans, score_plans, plan_prompt, check_choices
from training_lab.contracts import loads
from training_lab.formatting import unfence
from .plans import chat
from .teacher import ROOT, SHA

def export(path):
    d=np.load(ROOT/'planning.npz',allow_pickle=False)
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

def generate(m,p):
    ids=m.tokenize(chat(p).encode(),special=True)
    if len(ids)>768: raise ValueError('Input exceeds experiment budget')
    return m(ids,temperature=0,repeat_penalty=1.0,max_tokens=256,stop=['<|im_end|>'])['choices'][0]['text']

def reviewed_choices(m,case):
    answer=loads(unfence(generate(m,plan_prompt(**case))))
    check_choices(case["allowed"],answer)
    guide=recommend(case["allowed"],case["evidence"]["analysis"])
    conflicts=[k for k in guide if k!="rationale" and guide[k]!=answer[k]]
    if conflicts:
        raise ValueError("Review required for "+", ".join(conflicts))
    return answer

def propose(m,job):
    """Opt-in bridge for a trusted Training Lab job. No optimizer or approval."""
    from training_lab.teacher import merge_choices, planning_evidence
    from training_lab.data_science import limits
    template=job["proposal_template"]
    case=dict(allowed=limits(template),evidence=planning_evidence(job))
    return {"plan":merge_choices(template,reviewed_choices(m,case))}

def main():
    path,mode=sys.argv[1:3]
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA: raise ValueError('Wrong model')
    adapter=None
    if mode!='base':
        adapter=str(ROOT/'planning.gguf')
        export(adapter)
    m=Llama(model_path=path,n_ctx=1024,n_threads=10,n_threads_batch=12,lora_path=adapter,verbose=False)
    if mode=='propose':
        case=json.loads(open(sys.argv[3],encoding='utf8').read())
        answer=reviewed_choices(m,case)
        print(json.dumps(answer))
        return
    assert mode in ('base','candidate')
    cases=[r for r in practice_plans() if r['split']=='development']
    tasks=[dict(id=r['id'],**r['scenario']) for r in cases]
    answers={}
    for r in cases:
        answers[r['id']]=generate(m,r['prompt'])
        print(r['id'],answers[r['id']],flush=True)
    result=score_plans(tasks,answers)
    print(result)
    (ROOT/(mode+'.json')).write_text(json.dumps(dict(result=result,answers=answers),indent=2))

if __name__=='__main__': main()


