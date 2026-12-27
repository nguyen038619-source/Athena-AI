"""Render a standalone training log from saved reports."""
import json,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]/'teacher_model/harness'
def read(n): return json.loads((root/(n+'.json')).read_text())
runs=[]
for k,n in zip(['replay_first','replay_second','replay'],[96,192,312]):
    curve=read(k+'_curve')
    assert [r['step'] for r in curve]==list(range(len(curve)))
    runs.append(dict(n=n,curve=curve,probe=read(k+'_eval')['trained']['correct'],
        audit=read('replay_previous_audit' if k=='replay_second' else 'replay_audit')['replay' if k!='replay_first' else k]['correct']))
s=read('retention_run/results')
html="""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Athena | Training log</title>
<style>
*{box-sizing:border-box}body{background:#101619;color:#eff4ed;font:16px/1.55 system-ui;margin:auto;padding:30px 18px;max-width:920px}section{border:1px solid #354345;border-radius:15px;background:#182125;margin:18px 0;padding:22px}small{font:600 12px monospace;letter-spacing:1px;color:#c2e899}h1{font-size:clamp(26px,5vw,40px);margin:12px 0 0}h2{font-size:20px;margin:0 0 10px}p{color:#b6c2c5;font-size:14px}input{width:100%;accent-color:#c2e899}button,select{padding:9px 13px;border:1px solid #506059;background:#242e31;color:white;border-radius:6px;cursor:pointer}header{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}svg{width:100%;margin:12px auto}b{color:#c2e899}table{width:100%;border-collapse:collapse;text-align:right;font-size:14px}td,th{padding:10px 3px;border-bottom:1px solid #344345}th:first-child,td:first-child{text-align:left}summary{cursor:pointer}#values{font-variant-numeric:tabular-nums}div{overflow:auto}
</style><small>ATHENA &nbsp; / &nbsp; RECORDED EXPERIMENT</small><h1>Learning what to preserve</h1><p>Qwen 7B teacher · Choose which coding skill to protect when learning another one.</p>
<section><header><h2>Teacher training loss</h2><select id=run aria-label="Training run"></select></header>
<svg viewBox="0 0 800 210" role=img aria-label="Loss over optimizer steps"><path d="M0 5H800 M0 105H800 M0 205H800" stroke="#465253"/><polyline id=line fill="none" stroke="#c2e899" stroke-width="3"/><circle id=mark r=6 fill="white"/></svg>
<header><div id=values></div><button id=play>Replay steps</button></header><input type=range min=0 aria-label="Optimizer step" id=slider>
<p>Drag the slider to inspect any step. Lower loss means a better fit to the practice labels. Each run starts from the same frozen teacher.</p></section>
<section><h2>Teacher checks</h2><table><thead><tr><th>Version</th><th>Practice</th><th>16 prompts</th><th>28 prompts</th></tr></thead><tbody id=results><tr><td>Original</td><td>—</td><td>8/16</td><td>17/28</td></tr></tbody></table>
<p>These are repeated development checks. Later runs used lessons from earlier mistakes. The two prompt sets use different wording and contain related tasks.</p></section>
<section><h2>Student results</h2><div><table><thead><tr><th>Stage</th><th>Gradients</th><th>Classification</th><th>Statistics</th><th>Errors</th><th>Total</th></tr></thead><tbody id=student></tbody></table></div>
<p>The same student started both 160-step runs. The protected run penalized changes to classification predictions. Each solved task passed all 4,096 numerical inputs.</p><details><summary>Inspect all 12 tasks</summary><div><table id=tasks><tr><th>Inputs passed</th><th>Standard</th><th>Protected</th></tr></table></div></details></section>
<script>
const D=DATASET,$=id=>document.getElementById(id);let timer;
D.runs.forEach((r,i)=>{let last=r.curve.at(-1);$('run').add(new Option('Run '+(i+1)+' · '+r.n+' lessons',i));$('results').innerHTML+='<tr><td>Run '+(i+1)+'</td><td>'+last.correct+'/'+r.n+'</td><td>'+r.probe+'/16</td><td>'+r.audit+'/28</td></tr>'});
function draw(){let c=D.runs[$('run').selectedIndex].curve,i=+$('slider').value,r=c[i],x=j=>j*800/(c.length-1),y=v=>205-v*100;
$('line').setAttribute('points',c.slice(0,i+1).map((a,j)=>x(j)+','+y(a.loss)).join(' '));$('mark').setAttribute('cx',x(i));$('mark').setAttribute('cy',y(r.loss));$('values').innerHTML='Step '+i+' / '+(c.length-1)+' · Loss <b>'+r.loss.toFixed(3)+'</b> · '+r.correct+' correct'}
function set(){clearInterval(timer);$('slider').max=D.runs[$('run').selectedIndex].curve.length-1;$('slider').value=$('slider').max;draw()}
$('run').selectedIndex=2;$('run').onchange=set;set();$('slider').oninput=()=>{clearInterval(timer);draw()};$('play').onclick=()=>{clearInterval(timer);$('slider').value=0;draw();timer=setInterval(()=>{let s=$('slider');s.value=+s.value+1;draw();if(s.value===s.max)clearInterval(timer)},24)};
['guided','guided_second','protected'].forEach((k,i)=>{let v=D.student[k];$('student').innerHTML+='<tr><td>'+['Start','Standard','Protected'][i]+'</td>'+['gradients','classification','statistics','errors'].map(skill=>'<td>'+v.skills[skill].join('/')+'</td>').join('')+'<td>'+v.tasks+'/12</td></tr>'});
D.before.forEach((r,i)=>{let row=$('tasks').insertRow();for(let text of [r.task,r.correct,D.after[i].correct])row.insertCell().textContent=text})
</script></html>"""
payload=dict(runs=runs,student=s,before=read('retention_run/guided_second'),after=read('retention_run/protected'))
Path(sys.argv[1]).write_text(html.replace('DATASET',json.dumps(payload).replace('<',r'\u003c')),encoding='utf8')
