"""Evaluate syntax trees without executing generated programs."""
import ast,hashlib,json,sys
from .loops import PREFIX,TEST
from .trial import load
from .run import generate,SHA,ROOT
from .repair import judge
from training_lab.formatting import unfence

def main(path,mode,query=None):
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA: raise ValueError('Wrong base')
    m=load(path,mode)
    if query:
        from .bindings import bind
        code=bind(generate(m,PREFIX+query))
        if judge(code).status!='completed': raise ValueError('Static check failed')
        print(code)
        return
    results=[]
    for prompt,want in TEST:
        raw=generate(m,PREFIX+prompt)
        answer=unfence(raw).strip()
        report=judge(answer)
        try: exact=ast.dump(ast.parse(answer))==ast.dump(ast.parse(want))
        except SyntaxError: exact=False
        results.append(dict(prompt=prompt,reference=want,raw=raw,matched=exact,status=report.status,
                            findings=[f.rule_id for f in report.findings]))
        print(len(results),exact,flush=True)
    summary=dict(matched=sum(r['matched'] for r in results),completed=sum(r['status']=='completed' for r in results),rows=results)
    print(mode,summary['matched'],summary['completed'])
    (ROOT/('loops_'+mode+'.json')).write_text(json.dumps(summary,indent=2))
if __name__=='__main__': main(*sys.argv[1:])


