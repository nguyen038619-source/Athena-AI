"""Train in rounds and keep only versions that measure better. The student's base model never changes."""
import copy,json,math,os,re,shutil,signal,sys
from pathlib import Path
from .policy import SKILLS

DEFAULT=dict(rank=16,steps=160,rate=.001)
SETTINGS=[dict(rank=r,steps=s,rate=v) for s in (160,320) for v in (.001,.002) for r in (16,32)]  # Gentlest first.
LIMITS="One run on small sets of short Python expressions. The 12 test tasks were also used in earlier experiments, so this doesn't show general coding skill."

def measured(result,like=None):
    """Copy the numbers a decision needs, and refuse a result that can't be compared fairly."""
    try:
        skills={str(k):[passed,total] for k,(passed,total) in result['skills'].items()}
        numbers=[result['tasks'],*(n for pair in skills.values() for n in pair)]
        fair=(skills and type(result['cases']) in (int,float) and math.isfinite(result['cases']) and all(type(n) is int and n>=0 for n in numbers) and all(a<=b for a,b in skills.values())
              and result['tasks']==sum(a for a,_ in skills.values()) and (like is None or {k:v[1] for k,v in skills.items()}=={k:v[1] for k,v in like['skills'].items()}))
    except (KeyError,TypeError,ValueError,AttributeError): fair=False
    if not fair: raise ValueError('INVALID_CHECK_RESULT')
    return dict(tasks=result['tasks'],cases=result['cases'],skills=skills)

def total(check): return sum(n for _,n in check['skills'].values())
def dropped(check,parent): return [k for k in parent['skills'] if check['skills'][k][0]<parent['skills'][k][0]]

def finite(value):
    if isinstance(value,dict): return all(map(finite,value.values()))
    if isinstance(value,(list,tuple)): return all(map(finite,value))
    return not isinstance(value,float) or math.isfinite(value)

def valid_settings(choice):
    try: return any(all(type(choice[k]) in (int,float) and choice[k]==s[k] for k in s) for s in SETTINGS)
    except (KeyError,TypeError): return False

def pick(choice,scores,failed):
    """Use the teacher's lesson if it is allowed and still open, or else the weakest skill not tried since the last improvement."""
    skills=scores['skills']
    focuses=[k for k in SKILLS if k in skills]+['balanced']
    focus=choice.get('focus') if isinstance(choice,dict) else None
    allowed=valid_settings(choice)
    settings,reasons={k:choice[k] for k in DEFAULT} if allowed else dict(DEFAULT),[]
    if not isinstance(focus,str) or focus not in focuses: reasons.append('The teacher did not name a supported skill.')
    elif focus in failed: reasons.append('This lesson already failed on this version.')
    elif focus!='balanced' and skills[focus][0]==skills[focus][1]: reasons.append('The student already solves every check for this skill.')
    if reasons:
        left=[k for k in focuses[:-1] if k not in failed and skills[k][0]<skills[k][1]]
        focus=min(left,key=lambda k:skills[k][0]/skills[k][1]) if left else 'balanced'
    if not allowed: reasons.append('The teacher asked for settings outside the limits.')
    reason=' '.join(reasons) or None
    return dict(focus=focus,**settings),reason

def next_settings(used,forgot):
    """Go gentler after forgetting, stronger after learning too little."""
    left=[s for s in SETTINGS if s not in used]
    if not left: return None
    here=SETTINGS.index(used[-1])
    below,above=[s for s in left if SETTINGS.index(s)<here],[s for s in left if SETTINGS.index(s)>here]
    return (below[-1] if below else above[0]) if forgot else (above[0] if above else below[-1])

def plan_of(choice):
    focus=choice['focus']
    return dict(skill_ids=SKILLS if focus=='balanced' else [focus],evidence_ids=['baseline'],
                hyperparameters=dict(steps=choice['steps'],rank=choice['rank'],learning_rate=choice['rate']),rationale='First lesson, chosen from the prompt and the check scores. Focus: '+focus+'.')

def attempt(tools,name,parent,choice,protect,extra,uniform=False):
    """Train one version. A failure or a non-finite loss costs that version, not the run."""
    try: loss=tools.train(name,parent,dict(choice),list(protect),copy.deepcopy(extra),uniform=uniform)
    except Exception as e:
        text=str(e)
        return None,'training_failed: '+(text if re.fullmatch('[A-Z_]{1,60}',text) else type(e).__name__)
    if not isinstance(loss,dict) or not finite(loss): return None,'non_finite_loss'
    return loss,None

def improve(tools,goal,save,max_rounds=4,tries=2):
    if type(max_rounds) is not int or type(tries) is not int or max_rounds<1 or tries<1: raise ValueError('INVALID_ROUND_LIMITS')
    report=dict(goal=goal,rounds=[],best='base',limits=LIMITS)
    try: return rounds(tools,goal,save,max_rounds,tries,report)
    except BaseException as e:
        report['error']=type(e).__name__
        save(report)
        raise

def rounds(tools,goal,save,max_rounds,tries,report):
    base=scores=measured(tools.check('base','check'))
    report['check']=base
    save(report)
    best,failed,history,extra,used_steps='base',set(),[],[],0
    while True:
        solved_all=scores['tasks']==total(scores)
        if solved_all or len(history)==max_rounds or 'balanced' in failed and all(k in failed or a==b for k,(a,b) in scores['skills'].items()):
            stopped='all_checks_solved' if solved_all else 'round_limit' if len(history)==max_rounds else 'no_lesson_helped'
            break
        try: asked=tools.choose(goal,copy.deepcopy(scores['skills']),copy.deepcopy(history))
        except Exception as e: asked=None; report.setdefault('teacher_errors',[]).append(type(e).__name__)  # The measured scores can still pick a lesson.
        if not history and isinstance(asked,dict) and asked.get('focus')=='unsupported': raise ValueError('UNSUPPORTED_TRAINING_GOAL')
        choice,fallback=pick(asked,scores,failed)
        if not history: report.update(teacher_choice=dict(choice),plan=plan_of(choice))
        focus,protect=choice['focus'],[k for k,(solved,_) in scores['skills'].items() if solved]
        row=dict(round=len(history)+1,focus=focus,choice=dict(choice),fallback=fallback,protect=protect,parent=best,candidates=[],kept=None)
        report['rounds'].append(row)
        save(report)
        try: found=tools.harvest(best,focus) or []
        except Exception as e: found=[]; row['harvest_error']=type(e).__name__  # Extra practice is optional.
        for item in found:
            if item not in extra: extra.append(copy.deepcopy(item))
        row['extra_exercises']=len(extra)
        used,winner=[],None
        settings={k:choice[k] for k in DEFAULT}
        while settings and len(used)<tries:
            settings=SETTINGS[SETTINGS.index(settings)]
            name=f"round{row['round']}_try{len(used)+1}"
            used.append(settings)
            entry=dict(name=name,settings=dict(settings),check=None,kept=False,reason=None,loss=None)
            row['candidates'].append(entry)
            forgot=False
            entry['loss'],entry['reason']=attempt(tools,name,best,dict(focus=focus,**settings),protect,extra)
            if entry['loss'] is not None:
                try: result=entry['check']=measured(tools.check(name,'check'),base)
                except Exception as e: result=None; entry['reason']='check_failed: '+type(e).__name__
                forgot=dropped(result,scores) if result else False
                if not result: pass
                elif forgot: entry['reason']='forgot: '+', '.join(forgot)
                elif result['tasks']<=scores['tasks']: entry['reason']='no_new_check_solved'
                else:
                    entry['reason']='better'
                    if winner is None or (result['tasks'],result['cases'])>(winner['check']['tasks'],winner['check']['cases']): winner=entry
            save(report)
            settings=next_settings(used,forgot or entry['loss'] is None)
        for entry in row['candidates']:
            if entry['reason']=='better' and entry is not winner: entry['reason']='another_try_was_better'
        if winner:
            winner['kept']=True
            best,scores,failed=winner['name'],winner['check'],set()
            used_steps+=winner['settings']['steps']
            row['kept']=report['best']=best
        else:
            row['kept']=False
            failed.add(focus)
        history.append(dict(round=row['round'],focus=focus,kept=bool(winner),solved=scores['tasks'],total=total(scores)))
        save(report)
    return final(tools,save,report,best,stopped,used_steps)

def final(tools,save,report,best,stopped,steps):
    """Confirm once on unseen exercises, then open the test tasks once. Nothing is trained on or chosen by the test."""
    report.update(stopped_because=stopped,confirm=dict(base=None,best=None))
    save(report)
    if best!='base':
        confirm=report['confirm']
        confirm['base']=measured(tools.check('base','confirm'))
        confirm['best']=measured(tools.check(best,'confirm'),confirm['base'])
        if confirm['best']['tasks']<=confirm['base']['tasks']:
            confirm.update(rejected=best,reason='It was not better than the base model on the confirm exercises.')
            best=report['best']='base'
        save(report)
    tested=False
    if best!='base':  # The control gets the same number of steps, with no lesson focus.
        loss,problem=attempt(tools,'uniform','base',dict(DEFAULT,focus='balanced',steps=steps),[],[],True)
        report['uniform_loss' if loss is not None else 'uniform_problem']=loss if loss is not None else problem
        tested=loss is not None
        save(report)
    base=measured(tools.check('base','test'))
    chosen=measured(tools.check(best,'test'),base) if best!='base' else copy.deepcopy(base)
    control=measured(tools.check('uniform','test'),base) if tested else copy.deepcopy(base) if best=='base' else None
    report.update(base=base,guided=chosen,gain_over_base=chosen['tasks']-base['tasks'],gain_over_uniform=chosen['tasks']-control['tasks'] if control else None)
    if control: report['uniform']=control
    report['promoted']=False
    save(report)
    return report

def write(path,text):
    """Replace a file in one step, so a reader never sees half of it."""
    path=Path(path); part=path.with_name(path.name+'.part')
    part.write_text(text,encoding='utf8')
    os.replace(part,path)

class StudentTools:
    """The real student and teacher. Loads the model packages only when it is created."""
    def __init__(self,teacher,student,folder,seed=4242):
        import numpy as np
        from .cache import collect
        from .mine import mine
        from ..skills.curriculum import exercise
        from .lessons import NAMES,exercises
        self.np,self.teacher,self.student,self.folder,self.seed=np,teacher,student,Path(folder),seed
        self.exercise,self.trained,self.last=exercise,0,None
        self.train_set=exercises('train')
        # Every eighth practice exercise is held out of the updates and decides when to stop them.
        rows=[dict(split='held' if i%8==7 else 'train',**exercise((r['task'],r['answer']),names)) for i,r in enumerate(self.train_set) for names in NAMES]
        self.held={r['task'] for i,r in enumerate(self.train_set) if i%8==7}
        self.work=self.folder/'work'; self.work.mkdir()
        raw,hard=self.work/'raw.npz',self.work/'features.npz'
        words=[':=','def','return','import','lambda','```','targets','predictions','gradients',*(n for names in NAMES for n in names)]
        collect(student,raw,rows,[space+w for w in words for space in ('',' ')])
        mine(student,raw,hard)
        raw.unlink()
        with np.load(hard,allow_pickle=False) as d: self.data={k:d[k] for k in ('X','Y','W','vocab','tasks','train')}
        self.skill={r['task']:r['skill'] for r in self.train_set}

    def check(self,name,split):
        from .student import evaluate
        from .lessons import exercises
        if split=='test': return self.result(evaluate(self.student,self.folder,name),name)
        from ..skills.select_answer import parse
        from ..skills.check import interpret
        def oracle(code):
            tree=parse(code)
            return lambda row:interpret(tree,dict(zip('xpg',row)))
        items=[(r['task'],r['skill'],oracle(r['answer'])) for r in exercises(split)]
        result=self.result(evaluate(self.student,self.folder,name,items=items,label=split),name+'_'+split)
        if split=='check': self.last=dict(self.last or {},**{name:result['skills']})
        return result

    def result(self,scores,file): return dict(scores,rows=json.loads((self.folder/(file+'.json')).read_text()))

    def choose(self,goal,counts,history):
        # The policy adapter knows only this prompt. The loop itself uses the history to turn down repeats.
        from .session import decide,teacher
        model=teacher(self.teacher,self.work,True)
        try: return decide(model,goal,counts,True)
        finally: model.close()

    def harvest(self,name,focus,limit=16,samples=3):
        """Sample the student's own answers to practice exercises. Keep only those right on every check."""
        from llama_cpp import Llama
        from training_lab.formatting import unfence
        from ..plans import chat
        from ..skills.select_answer import parse,matches,testdata
        from ..skills.check import interpret
        from ..skills.trial import prompt
        pool=[r for r in self.train_set if focus in (r['skill'],'balanced') and r['task'] not in self.held]
        start=self.trained*limit%max(1,len(pool)); pool=(pool[start:]+pool[:start])[:limit]
        model=Llama(model_path=str(self.student),n_ctx=512,n_threads=8,n_threads_batch=10,verbose=False,
                    lora_path=None if name=='base' else str(self.folder/(name+'.gguf')))
        found=[]
        try:
            for i,r in enumerate(pool):
                truth,ids=parse(r['answer']),model.tokenize(chat(prompt(r['task'])).encode(),special=True)
                seen={r['answer']}
                for j in range(samples):
                    raw=model(ids,temperature=.7,top_p=.95,repeat_penalty=1.0,max_tokens=64,stop=['<|im_end|>'],seed=self.seed+100*i+j)['choices'][0]['text']
                    text=unfence(raw).strip()
                    if text in seen: continue
                    seen.add(text)
                    try: tree=parse(text)
                    except (ValueError,SyntaxError,RecursionError): continue
                    if all(matches(tree,row,interpret(truth,dict(zip('xpg',row)))) for row in testdata()): found.append(dict(r,answer=text))
        finally: model.close()
        return found

    def extra_features(self,extra):
        """Hidden states of the verified answers, for tokens the adapter can already change."""
        from .cache import collect
        from ..skills.trial import prompt
        file=self.work/'extra.npz'
        collect(self.student,file,[dict(split='train',task=r['task'],prompt=prompt(r['task']),answer=r['answer']) for r in extra])
        with self.np.load(file,allow_pickle=False) as d:
            known=self.np.isin(d['Y'],self.data['vocab'])
            return d['X'][known],d['Y'][known],d['tasks'][known]

    def train(self,name,parent,choice,protect,extra,uniform=False):
        from .optimize import fit
        from .student import export
        np,d=self.np,self.data
        known=np.isin(d['Y'],d['vocab'])
        x,y,tasks,train=(d[k][known] for k in ('X','Y','tasks','train'))
        if extra:
            ex,ey,et=self.extra_features(extra)
            x,y,tasks,train=np.vstack((x,ex)),np.r_[y,ey],np.r_[tasks,et],np.r_[train,np.ones(len(ey),bool)]
        focus,misses=choice['focus'],(self.last or {}).get(parent,{})
        def weight(task):
            skill=self.skill[task]
            solved,count=misses.get(skill,(0,0))
            missed=(count-solved)/count if count else 0
            return 1. if uniform else (3. if skill==focus else 1.)*(1+missed)
        # Every exercise counts the same whatever its length, so long answers don't crowd out short ones.
        titles,where,tokens=np.unique(tasks,return_inverse=True,return_counts=True)
        weights=(np.array([weight(str(t)) for t in titles])/tokens)[where]
        guarded=[] if uniform else [k for k in protect if k!=focus]
        keep=np.array([self.skill[str(t)] in guarded for t in titles])[where]
        prior=None
        if parent!='base':
            with np.load(self.folder/(parent+'.npz'),allow_pickle=False) as old: prior=(old['A'],old['B'])
        self.trained+=1
        a,b,loss=fit(x,np.searchsorted(d['vocab'],y),d['W'],train,weights,keep,choice,seed=self.seed+self.trained,prior=prior)
        arrays,part=dict(A=a,B=b,vocab=d['vocab']),self.folder/(name+'.part.npz')
        np.savez_compressed(part,**arrays); os.replace(part,self.folder/(name+'.npz'))
        part=self.folder/(name+'.gguf.part')
        export(part,arrays); os.replace(part,self.folder/(name+'.gguf'))
        return loss

    def finish(self,report):
        """Save the winner under the name other commands read. Undone versions keep only their small file."""
        best=report['best']
        for kind in ('.json',) if best=='base' else ('.json','.npz','.gguf'): shutil.copyfile(self.folder/(best+kind),self.folder/('guided'+kind))
        for file in self.folder.glob('round*.gguf'): file.unlink()

def run(args):
    from .session import prepare,SHA,STUDENT
    folder=prepare(args)
    head=dict(policy='improve',teacher_sha256=SHA,student_sha256=STUDENT,seed=4242)
    def save(report): write(folder/'report.json',json.dumps(dict(head,**report),indent=2,allow_nan=False))
    signal.signal(signal.SIGTERM,lambda *_:sys.exit(143))  # Stopping from the app still clears the working files.
    try:
        tools=StudentTools(args.teacher,args.student,folder)
        report=improve(tools,args.goal,save,args.rounds)
        tools.finish(report)
    finally: shutil.rmtree(folder/'work',ignore_errors=True)
    return dict(head,**report)
