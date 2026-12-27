"""Score loop adapter on previous formula prompts without changing saved results."""
import hashlib,json,sys
from .trial import NEW,answers,prompt,load
from .run import generate,SHA,ROOT
from .select_answer import parse,matches,testdata

def main(path):
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA: raise ValueError('Wrong base')
    model=load(path,'loop_head')
    rows=[]
    for i,title in enumerate(NEW):
        code=generate(model,prompt(title))
        try:
            tree=parse(code)
            n=sum(matches(tree,row,answers(*row)[i]) for row in testdata())
        except (ValueError,SyntaxError,RecursionError): n=0
        rows.append(dict(task=title,answer=code,passed=n))
    result=dict(solved=sum(r['passed']==4096 for r in rows),rows=rows)
    print(result['solved'])
    (ROOT/'loop_retention.json').write_text(json.dumps(result,indent=2))
if __name__=='__main__': main(sys.argv[1])

