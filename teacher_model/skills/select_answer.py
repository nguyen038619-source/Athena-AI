"""Example-gated inference for ML expressions."""
import ast,math,json,random,sys,hashlib
from .trial import NEW,answers,prompt,load
from .run import generate,ROOT,SHA
from .check import interpret,judge,expected
from .curriculum import DEV
from training_lab.formatting import unfence

MODES=('base','contrast','coding')
PROBES=[([2,-1,0,5],[-2,0,3,5],[3,-5,0,1]),([4],[3],[-2])]
def parse(text):
    text=unfence(text).strip()
    if len(text)>512: raise ValueError('length')
    tree=ast.parse(text,mode='eval').body
    if sum(1 for _ in ast.walk(tree))>80: raise ValueError('size')
    result=judge('def metric(x,p,g):\n    return '+text)
    if result.status!='completed' or any(f.rule_id=='PY.LITERAL_ZERO_DIVISOR' for f in result.findings):
        raise ValueError('CodeJudge rejected')
    return tree

def matches(tree,row,value):
    try:
        got=interpret(tree,dict(zip('xpg',row)))
        def equal(a,b): return type(a) in (float,int,bool) and math.isclose(a,b,abs_tol=1e-9)
        if isinstance(value,list):
            return isinstance(got,list) and len(got)==len(value) and all(equal(a,b) for a,b in zip(got,value))
        return equal(got,value)
    except (ArithmeticError,ValueError,TypeError,LookupError,AttributeError,RecursionError): return False

def choose(options,examples):
    if not examples: raise ValueError('Expected example outputs required')
    for key,code in options.items():
        try: tree=parse(code)
        except (ValueError,SyntaxError,RecursionError): continue
        if all(matches(tree,row,want) for row,want in examples): return key
    return None

def testdata():
    rng=random.Random(9761)
    for i in range(4096):
        n=rng.randint(1,15)
        yield tuple([rng.randint(-12,12)/(1 if i%2 else 4) for _ in range(n)] for _ in range(3))

def benchmark(fresh):
    tasks=NEW if fresh else [t for t,_ in DEV]
    oracle=answers if fresh else expected
    data={}
    for mode in MODES:
        file='trial_'+mode if fresh else ('candidate' if mode=='coding' else mode)
        saved=json.loads((ROOT/(file+'.json')).read_text())
        data[mode]=saved if fresh else [r['answer'] for r in saved['rows']]
    rows=[]
    for i,title in enumerate(tasks):
        options={k:v[i] for k,v in data.items()}
        probes=[(row,oracle(*row)[i]) for row in PROBES]
        chosen=choose(options,probes)
        scores={}
        for mode,code in options.items():
            try: tree=parse(code)
            except (ValueError,SyntaxError,RecursionError):
                scores[mode]=0
                continue
            scores[mode]=sum(matches(tree,row,oracle(*row)[i]) for row in testdata())
        scores['selected']=scores.get(chosen,0)
        rows.append(dict(title=title,chosen=chosen,scores=scores))
    totals={k:sum(r['scores'][k]==4096 for r in rows) for k in (*MODES,'selected')}
    report=dict(tasks_passed=totals,inputs_per_task=4096,abstained=sum(r['chosen'] is None for r in rows),rows=rows)
    print(totals,report['abstained'])
    (ROOT/('fresh.json' if fresh else 'development.json')).write_text(json.dumps(report,indent=2))

def request(path,file):
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA: raise ValueError('Wrong model')
    case=json.loads(open(file,encoding='utf8').read())
    for mode in MODES:
        m=load(path,mode)
        try: code=generate(m,prompt(case['task']))
        finally: m.close()
        if choose({mode:code},case['examples']):
            print(json.dumps(dict(mode=mode,expression=unfence(code).strip())))
            return
    print(json.dumps(dict(abstain=True)))
if __name__=='__main__':
    if len(sys.argv)>1: request(*sys.argv[1:])
    else:
        benchmark(False)
        benchmark(True)

