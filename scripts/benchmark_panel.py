"""Regenerate the Training Lab snapshot and the offline judge view from checked-in reports."""
from pathlib import Path
import json,sys
from xml.etree import ElementTree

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
b=report['base']['tasks']
wins=sum(r['guided']['tasks']>r['uniform']['tasks'] for r in reps)
def bar(label,count,color):
    return f'<div class="list-row"><div style="width:25%;">{label}</div><div style="width:57%; height:8dp; background-color:#303638;"><div style="width:{100*count/36:.3f}%; height:8dp; background-color:{color};"></div></div><div style="width:15%; text-align:right; color:{color};">{count/3:.1f} / 12</div></div>'
panel=f"""<div id="benchmark-snapshot" class="panel">
<div class="panel-heading">SAVED BENCHMARK / QWEN2.5-CODER 0.5B / ROUND 1</div>
<p><strong>Tasks solved on average</strong>   |   3 seeds, 12 Python tasks, 4,096 inputs per task</p>
{bar('Original student',b*3,'#afb9c1')}
{bar('Uniform training',u,'#9cbbe0')}
{bar('Athena-guided',g,'#bfdda5')}
<div class="list-row"><strong>Seed</strong><strong>Uniform</strong><strong>Guided</strong><strong>Difference</strong></div>"""
for r in reps:
    x,y=r['uniform']['tasks'],r['guided']['tasks']
    panel+=f'<div class="list-row"><span>{r["seed"]}</span><span>{x} / 12</span><span>{y} / 12</span><span>{y-x:+d} tasks</span></div>'
panel+=f"""<p>Guided training won {wins} of 3 runs. The mean difference was {(g-u)/3:+.2f} tasks. Three runs are too few to establish a reliable advantage.</p>
<p class="muted">Round 2 on seed {report['seed']} only: guided {report['guided_second']['tasks']}/12, uniform {report['uniform_second']['tasks']}/12. Source: teacher_model/harness/results/report.json and replications.json. This snapshot is independent of the selected run.</p></div>"""
ElementTree.fromstring(panel)
page=root/'ui/documents/training-lab.rml'
content=page.read_text(encoding='utf8')
start=content.index('\n')+1
end=content.index('<div class="panel"><div class="panel-heading">SESSION</div>')
require(end==start or content[start:end].startswith('<div id="benchmark-snapshot"'))
page.write_text(content[:start]+panel+'\n'+content[end:],encoding='utf8',newline='\n')
payload=dict(runs=runs,base=base,goal=report['goal'],plan=report['teacher_choice'])
html=Path(__file__).with_name('benchmark.html.in').read_text(encoding='utf8')
Path(sys.argv[1] if len(sys.argv)>1 else 'Athena-Benchmark.html').write_text(html.replace('/*DATA*/',json.dumps(payload).replace('<',r'\u003c')),encoding='utf8')
print('Validated 9 sets of 12 answers.',g,u,wins)
