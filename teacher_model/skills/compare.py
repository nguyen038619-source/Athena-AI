"""Compare saved generations after identical Athena fence handling."""
import json
from training_lab.formatting import unfence
from .check import score
from .repair import ROOT
from .curriculum import DEV

def evaluate(mode):
    rows=json.loads((ROOT/(mode+'.json')).read_text())['rows']
    assert [r['task'] for r in rows]==[t for t,_ in DEV]
    out=[score(i,unfence(r['answer']).strip()) for i,r in enumerate(rows)]
    return dict(accepted=sum(r['accepted'] for r in out),cases=sum(r['passed'] for r in out),
                errors=sum('error' in r for r in out),rows=out)
if __name__=='__main__':
    a,b=evaluate('base'),evaluate('candidate')
    result=dict(base=a,candidate=b,
                gained=[task for (task,_),x,y in zip(DEV,a['rows'],b['rows']) if y['accepted'] and not x['accepted']],
                lost=[task for (task,_),x,y in zip(DEV,a['rows'],b['rows']) if x['accepted'] and not y['accepted']])
    print(a['accepted'],a['cases'],b['accepted'],b['cases'],result['gained'],result['lost'])
    (ROOT/'comparison.json').write_text(json.dumps(result,indent=2))

