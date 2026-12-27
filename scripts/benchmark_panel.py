"""Regenerate the offline judge view from checked-in reports."""
from pathlib import Path
import json,sys

root=Path(__file__).resolve().parents[1]
data=root/'teacher_model/harness/results'
def read(name):
    return json.loads((data/(name+'.json')).read_text(encoding='utf8'))
def require(value):
    if not value: raise ValueError('Inconsistent benchmark records')
report=read('report')
reps=read('replications')
base=read('base')
names=[r['task'] for r in base]
require(len(set(names))==len(names)==12 and [r['seed'] for r in reps]==[4242,4243,4244])
def verify(rows,summary):
    require([r['task'] for r in rows]==names)
    require(all(type(r['correct']) is int and 0<=r['correct']<=4096 and r['passed'] is (r['correct']==4096) for r in rows))
    require(sum(r['passed'] for r in rows)==summary['tasks'] and sum(r['correct'] for r in rows)==summary['cases'])
    for k,v in summary['skills'].items():
        group=[r for r in rows if r['skill']==k]
        require([sum(r['passed'] for r in group),len(group)]==v)
    return rows
verify(base,report['base'])
runs=[]
for i,r in enumerate(reps):
    item={'seed':r['seed'],'round':1}
    for key in ['guided','uniform']:
        if i==0: require(r[key]==report[key])
        item[key]=verify(r[key]['answers'] if i else read(key),r[key])
    runs.append(item)
runs.append(dict(seed=report['seed'],round=2,**{k:verify(read(k+'_second'),report[k+'_second']) for k in ['guided','uniform']}))
def total(key): return sum(r[key]['tasks'] for r in reps)
g,u=total('guided'),total('uniform')
wins=sum(r['guided']['tasks']>r['uniform']['tasks'] for r in reps)
payload=dict(runs=runs,base=base,goal=report['goal'],plan=report['teacher_choice'])
html=Path(__file__).with_name('benchmark.html.in').read_text(encoding='utf8')
Path(sys.argv[1] if len(sys.argv)>1 else 'Athena-Benchmark.html').write_text(html.replace('/*DATA*/',json.dumps(payload).replace('<',r'\u003c')),encoding='utf8')
print('Validated 9 sets of 12 answers.',g,u,wins)
