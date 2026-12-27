"""Build the run-four replay and compare paired teacher predictions."""
import json,sys,html
from pathlib import Path
r=Path(__file__).resolve().parents[1]
h=r/'teacher_model/harness'
def read(n):return json.loads((h/n).read_text(encoding='utf8'))
ev=read('round4_results/evaluation.json')
curves=[read(n+'_curve.json') for n in ('replay','round4')]
old=(r/'docs/Athena-Training-Replay.html').read_text(encoding='utf8')
page=old.split('<section><h2>Teacher checks')[0].replace('Learning what to preserve','Which teacher generalizes better?')
page+='<section><h2>48 new requests</h2><p>Each teacher chose the skill to preserve, or indicated that none was specified. Only three wording patterns per skill were used for requests that specify protection.</p><table><tr><th>Teacher</th><th>Correct</th><th>Accuracy</th></tr>'
for key,name in [('base','Original 7B'),('replay','Run 3 · 312 examples'),('round4','Run 4 · 648 examples')]:
    rows=ev[key]['rows']
    assert len(rows)==48 and [x['goal'] for x in rows]==[x['goal'] for x in ev['base']['rows']]
    score=sum(x['target']==x['prediction'] for x in rows)
    assert score==ev[key]['correct']
    page+=f'<tr><td>{name}</td><td>{score}/48</td><td>{score/48:.1%}</td></tr>'
page+='</table><p>Run 3 remains the preferred retention adapter. Run 4 fit more practice examples but missed six more requests.</p><details><summary>Inspect the 11 misses from run 4</summary>'
names=dict(zip('ABCDE',['gradients','prediction errors','classification','statistics','none']))
for item in ev['round4']['rows']:
    if item['target']!=item['prediction']:
        page+='<p>'+html.escape(item['goal'])+'<br><b>Expected '+names[item['target']]+'</b> · Predicted '+names[item['prediction']]+'</p>'
page+='</details></section><section><h2>Student check · 12 coding tasks</h2><p>Three student adapters trained for 400 steps each. Seed 772 won on the development set. Each final task required 4,096 correct numerical inputs.</p><table><tr><th>Skill</th><th>Starting point</th><th>Selected student</th></tr>'
for key in ['gradients','classification','statistics','errors']:
    page+='<tr><td>'+key.title()+'</td>'
    for path in ['adaptive_run/guided.json','round4_results/mix772.json']:
        group=[v for v in read(path) if v['skill']==key]
        page+=f'<td>{sum(v["passed"] for v in group)}/{len(group)}</td>'
    page+='</tr>'
page+='</table><p>The student kept both classification tasks and went from 2 to 4 tasks solved. The prior protected student also solved 4 tasks, with a different mix. This benchmark was used before.</p></section>'
js=old[old.index('function draw()'):old.index("['guided','guided_second'")].replace('selectedIndex=2','selectedIndex=1')
page+='<script>const D={runs:'+json.dumps([dict(curve=c) for c in curves])+'},$=id=>document.getElementById(id);let timer;D.runs.forEach((v,i)=>$("run").add(new Option("Run "+(i+3),i)));'+js+'</script></html>'
Path(sys.argv[1]).write_text(page,encoding='utf8')



