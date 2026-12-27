"""Paired constrained generation on a frozen set of 24 policy probes."""
import sys,hashlib,json,tempfile
from pathlib import Path
from llama_cpp import Llama
import numpy as np
from .session import ROOT,decide,plan,SHA,export
from .policy import SKILLS,lessons
from .curriculum_v2 import extra
CASES=[
('gradients','Show the student how to keep large gradients bounded during optimization'),
('gradients','Learn Python expressions for a single step of stochastic gradient descent'),
('gradients','Please prioritize calculating the magnitude of the gradient'),
('errors','I need an implementation of the root mean square loss for a regressor'),
('errors','Make the agent better at coding residuals between predicted and true values'),
('errors','Teach the student to measure how far its numeric guesses are from the truth'),
('classification','Improve Python expressions for evaluating a classifier against integer labels'),
('classification','Help the student compute the percentage of correctly identified classes'),
('classification','Convert probability scores into 0 or 1 predictions'),
('statistics','Teach the learner to describe the spread of a numerical dataset'),
('statistics','Calculate minima and maxima over training samples'),
('statistics','Improve code for computing arithmetic averages'),
('balanced','I need the same amount of training for every topic you support'),
('balanced','Distribute the examples evenly among your four specialties'),
('unsupported','Sketch a city skyline'),
('unsupported','Create a chatbot for audio transcription')]
def cases():
    for i,(target,goal) in enumerate(CASES):
        yield 'direct',goal,{k:[(j+i+1)%4,4] for j,k in enumerate(SKILLS)},target
    for goal in ['Use the scores and teach the skill with the poorest pass rate','Which subject has the lowest fraction solved? Train that one']:
        for i,k in enumerate(SKILLS):
            c={name:[[2,9],[1,3],[3,5],[4,6]][(j-i)%4] for j,name in enumerate(SKILLS)}
            yield 'feedback',goal,c,k
def main(path,kind,output=None):
    if kind not in ('policy','policy_v2','adaptive'): raise ValueError('unknown policy')
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA: raise ValueError('Wrong model')
    train=[r['prompt'] for r in [*lessons(),*extra()]]
    with tempfile.TemporaryDirectory() as tmp:
        file=Path(tmp)/'adapter.gguf'
        with np.load(ROOT/(('policy_v2' if kind=='adaptive' else kind)+'.npz')) as d: export(file,d,True)
        m=Llama(model_path=path,n_ctx=1024,n_threads=10,n_threads_batch=12,lora_path=str(file),verbose=False)
        rows=[]
        for category,goal,c,target in cases():
            assert all(json.dumps(goal) not in p for p in train)
            answer=decide(m,goal,c,kind=='adaptive')
            if answer['focus']!='unsupported': plan(answer)
            rows.append(dict(trace=getattr(m,'routing',None),category=category,goal=goal,counts=c,expected=target,answer=answer,correct=target==answer['focus']))
            print(len(rows),target,answer['focus'],flush=True)
        m.close()
        scores={k:sum(r['correct'] for r in rows if r['category']==k) for k in ['direct','feedback']}
        (ROOT/((output or kind)+'_evaluation.json')).write_text(json.dumps(dict(scores=scores,rows=rows),indent=2))
        print(scores)
if __name__=='__main__': main(*sys.argv[1:])



