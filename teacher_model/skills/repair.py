"""Version 2 repair gate for stdin programs. Never executes submissions."""
import hashlib,json,sys
from pathlib import Path
import numpy as np
from codejudge import analyze, AnalysisRequest, SourceUnit
from training_lab.tool_network import compile_tool,solve
from teacher_model.compiler import Student
ROOT=Path(__file__).parent

def judge(code):
    unit=SourceUnit('draft.py','python',hashlib.sha256(code.encode()).hexdigest(),'utf-8',code)
    return analyze(AnalysisRequest(unit))

class Gate:
    def __init__(self,weights=None):
        if weights is not None:
            with np.load(weights) as d:
                self.w=[d[str(i)] for i in range(6)]
    def inputs(self,hidden,code,tool):
        r=judge(code)
        h=np.asarray(hidden,dtype='f')
        h=h/(np.linalg.norm(h)+1e-7)
        return np.r_[h,np.array([not tool['compiled'],bool(tool['undefined']),not tool['reads'],
            not tool['prints'],len(r.findings),len(r.structure),len(r.complexity_claims),
            r.status!='completed'],dtype='f')]
    def forward(self,x):
        a,b,c,d,e,f=self.w
        h=np.tanh(x@a+b)
        t=np.tanh(h@c+d)
        return h,t,1/(1+np.exp(-np.clip(t@e+f,-25,25)))
    def probability(self,x):
        return float(self.forward(x)[2].item())
    def train(self,x,y):
        rng=np.random.default_rng(914)
        self.w=[]
        for i,j in [(x.shape[1],128),(128,48),(48,1)]:
            self.w.extend([rng.normal(0,1/i**.5,(i,j)).astype('f'),np.zeros(j,'f')])
        for epoch in range(32):
            order=rng.permutation(len(x))
            for ids in np.array_split(order,32):
                u=x[ids]
                h,t,p=self.forward(u)
                g=(p-y[ids])/len(ids)
                k=(g@self.w[4].T)*(1-t*t)
                l=(k@self.w[2].T)*(1-h*h)
                for w,grad in zip(self.w,[u.T@l,l.sum(0),h.T@k,k.sum(0),t.T@g,g.sum(0)]):
                    w-=.12*grad

def drafts():
    # Reserve the final three families for validation.
    groups=[('sum','sum(x)'),('range','max(x)-min(x)'),('unique','len(set(x))'),
            ('largest','max(x)'),('smallest','min(x)'),('count','len(x)'),
            ('first','x[0]'),('last','x[-1]'),('sum of squares','sum(v*v for v in x)'),
            ('sum of magnitudes','sum(map(abs,x))'),('integer mean','sum(x)//len(x)'),
            ('number of positive entries','sum(v>0 for v in x)')]
    for i,(name,expr) in enumerate(groups):
        for n in range(1,25):
            q=f'Read a nonempty line of integers. Print {name} plus {n}.'
            src='x=list(map(int,input().split()))\n'
            val=f'({expr})+{n}'
            good=src+'print('+val+')'
            for s in [good,src+'y='+val+'\nprint(y)',src+'print('+val+',sep=" ")',
                      src+'result='+val+'\nprint(result)']:
                yield i,q,s,0
            for s in [good[:-1],good.replace('print','prnt'),good.replace('print','str'),
                      good.replace('input','inpt')]:
                if s!=good: yield i,q,s,1

def main(path):
    student=Student(path)
    gate=Gate()
    xs=[];ys=[];syntax=[];rules=[];families=[]
    for group,q,s,label in drafts():
        tool=compile_tool(s)
        xs.append(gate.inputs(student.hidden(q,s),s,tool))
        ys.append(label); families.append(group)
        syntax.append(not tool['compiled'])
        rules.append(bool(not tool['compiled'] or tool['undefined'] or not tool['prints'] or not tool['reads']))
        if len(xs)%192==0: print(len(xs),flush=True)
    x=np.stack(xs);y=np.asarray(ys,dtype='f')[:,None]
    train=np.asarray(families)<9
    gate.train(x[train],y[train])
    file=ROOT/'gate.npz'
    np.savez_compressed(file,**{str(i):w for i,w in enumerate(gate.w)})
    gate=Gate(file)
    def score(pred): return int((np.asarray(pred)[~train]==y[~train,0]).sum())
    result=dict(train=int(train.sum()),validation=int((~train).sum()),parameters=sum(w.size for w in gate.w),
                syntax=score(syntax),static_rules=score(rules),network=score(gate.forward(x)[2][:,0]>=.5))
    result['use_network']=result['network']>max(result['syntax'],result['static_rules'])
    (ROOT/'repair_results.json').write_text(json.dumps(result,indent=2))
    print(result)
if __name__=='__main__': main(sys.argv[1])

