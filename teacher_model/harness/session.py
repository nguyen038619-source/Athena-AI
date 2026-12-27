"""Prompt-driven, local experiment. No model-generated code is executed."""
import hashlib,json,sys,tempfile
from pathlib import Path
import numpy as np
from llama_cpp import Llama,LlamaGrammar
from training_lab.teacher import merge_choices
from training_lab.contracts import loads
from ..teacher import SHA
from ..compiler import SHA as STUDENT
from ..plans import chat
from .policy import SKILLS,prompt
from .student import evaluate,train,export
ROOT=Path(__file__).parent
GRAMMAR=r'''
root ::= "{\"focus\":\"" focus "\",\"rank\":" ("16" | "32") ",\"steps\":" ("160" | "320") ",\"rate\":" ("0.001" | "0.002") "}"
focus ::= "gradients" | "errors" | "classification" | "statistics" | "balanced" | "unsupported"
'''

def plan(choice):
    focus=choice['focus']
    if focus=='unsupported': raise ValueError('UNSUPPORTED_TRAINING_GOAL')
    if focus not in SKILLS+['balanced'] or choice['rank'] not in (16,32) or choice['steps'] not in (160,320) or choice['rate'] not in (.001,.002):
        raise ValueError('INVALID_TEACHER_CHOICE')
    template=dict(skill_ids=SKILLS,evidence_ids=['baseline'],hyperparameters=dict(steps=320,rank=32,learning_rate=.002))
    return merge_choices(template,dict(skill_ids=SKILLS if focus=='balanced' else [focus],evidence_ids=['baseline'],
               steps=choice['steps'],rank=choice['rank'],learning_rate=choice['rate'],
               rationale='Prompt and development results supplied to Qwen. Curriculum focus: '+focus+'.'))

def decide(model,goal,counts,adaptive=False):
    tokens=model.tokenize(chat(prompt(goal,counts)).encode(),special=True)
    if len(tokens)>944: raise ValueError('GOAL_TOO_LONG')
    grammar=LlamaGrammar.from_string(GRAMMAR,verbose=False)
    from llama_cpp import LogitsProcessorList
    from .feedback import Detector,resolve
    detector=Detector() if adaptive else None
    raw=model(tokens,logits_processor=LogitsProcessorList([detector]) if adaptive else None,grammar=grammar,max_tokens=80,temperature=0,repeat_penalty=1.0)['choices'][0]['text']
    choice=loads(raw)
    if not adaptive: return choice
    model.routing=dict(raw_choice=choice,feedback_score=detector.score)
    return resolve(choice,counts,detector.score)

def teacher(path,folder,adaptive=False):
    file=folder/'policy.gguf'
    with np.load(ROOT/('policy_v2.npz' if adaptive else 'policy.npz'),allow_pickle=False) as d: export(file,d,True)
    return Llama(model_path=str(path),lora_path=str(file),n_ctx=1024,n_threads=10,n_threads_batch=12,verbose=False)

def prepare(args):
    if args.second_pass and not args.train: raise ValueError('SECOND_PASS_NEEDS_TRAIN')
    if not args.goal.strip() or len(args.goal)>512: raise ValueError('INVALID_GOAL')
    for path,expected in [(args.teacher,SHA),(args.student,STUDENT)]:
        with open(path,'rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=expected: raise ValueError('WRONG_BASE_MODEL')
    folder=Path(args.output)
    folder.mkdir(parents=True,exist_ok=False)
    return folder

def run(args):
    if getattr(args,'improve',False):
        from .improve import run as improve
        return improve(args)
    folder=prepare(args)
    adaptive=getattr(args,'policy','adaptive')=='adaptive'
    report=dict(policy='adaptive' if adaptive else 'original',goal=args.goal,teacher_sha256=SHA,student_sha256=STUDENT,seed=4242)
    def save():
        (folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    report['development']=evaluate(args.student,folder,'base',True)
    model=teacher(args.teacher,folder,adaptive)
    try: report['teacher_choice']=decide(model,args.goal,report['development']['skills'],adaptive)
    finally: model.close()
    if adaptive: report['routing']=model.routing
    save()
    report['plan']=plan(report['teacher_choice'])
    save()
    if not args.train: return report
    from .cache import collect
    from .mine import mine
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        cache=Path(tmp)/'features.npz'
        hard=Path(tmp)/'hard.npz'
        collect(args.student,cache)
        mine(args.student,cache,hard)
        with np.load(hard,allow_pickle=False) as d:
            report['guided_loss']=train(d,folder,report['plan'])
            report['uniform_loss']=train(d,folder,report['plan'],True)
            if args.second_pass:
                report['feedback']=evaluate(args.student,folder,'guided',True)
                model=teacher(args.teacher,folder,adaptive)
                try: choice=decide(model,args.goal,report['feedback']['skills'],adaptive)
                finally: model.close()
                if adaptive: report['second_routing']=model.routing
                report['second_choice']=choice
                follow=plan(choice)
                report['second_plan']=follow
                save()
                for branch in ('guided','uniform'):
                    report[branch+'_second_loss']=train(d,folder,follow,branch=='uniform',seed=4245,prior=branch)
                report['second_feedback']=evaluate(args.student,folder,'guided_second',True)
                def key(row): return (row['tasks'],row['cases'])
                report['development_preference']='guided_second' if key(report['second_feedback'])>key(report['feedback']) else 'guided'
    modes=['base','guided','uniform']
    if args.second_pass: modes.extend(['guided_second','uniform_second'])
    for name in modes:
        report[name]=evaluate(args.student,folder,name)
        save()
    report['gain_over_base']=report['guided']['tasks']-report['base']['tasks']
    report['gain_over_uniform']=report['guided']['tasks']-report['uniform']['tasks']
    report['promoted']=False
    save()
    return report




