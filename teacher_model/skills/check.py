"""Small bounded arithmetic interpreter. No eval, exec, imports or attribute lookup in expressions."""
import ast,math,operator,random
from .repair import judge
from .curriculum import DEV

OPS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,
     ast.Div:operator.truediv,ast.FloorDiv:operator.floordiv,ast.Pow:operator.pow,
     ast.Eq:operator.eq,ast.NotEq:operator.ne,ast.Lt:operator.lt,ast.Gt:operator.gt,
     ast.LtE:operator.le,ast.GtE:operator.ge}
CALLS=dict(sum=sum,len=len,max=max,min=min,abs=abs,sorted=sorted,int=int,list=list,
           zip=lambda *args:list(zip(*args)))
def number(x):
    if type(x) not in (int,float,bool) or not abs(x)<=1e12: raise ValueError('numeric bound')
    return x

def interpret(tree,inputs):
    remaining=2000
    def walk(n,env):
        nonlocal remaining
        remaining-=1
        if remaining<0: raise ValueError('budget')
        def get(node): return walk(node,env)
        if isinstance(n,ast.Constant): return number(n.value)
        if isinstance(n,ast.Name): return env[n.id]
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,ast.USub): return -number(get(n.operand))
        if isinstance(n,ast.BinOp):
            a,b=number(get(n.left)),number(get(n.right))
            if isinstance(n.op,ast.Pow) and b not in (2,0.5): raise ValueError('power')
            return number(OPS[type(n.op)](a,b))
        if isinstance(n,ast.Compare) and len(n.ops)==1:
            return OPS[type(n.ops[0])](number(get(n.left)),number(get(n.comparators[0])))
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and not n.keywords:
            if n.func.id in env: raise ValueError('shadow')
            return CALLS[n.func.id](*(get(a) for a in n.args))
        if isinstance(n,ast.Subscript): return get(n.value)[get(n.slice)]
        if isinstance(n,ast.Slice): return slice(*(get(v) if v else None for v in (n.lower,n.upper,n.step)))
        if isinstance(n,(ast.ListComp,ast.GeneratorExp)) and len(n.generators)==1:
            gen=n.generators[0]
            if gen.is_async: raise ValueError('async')
            out=[]
            for item in get(gen.iter):
                local=env.copy()
                if isinstance(gen.target,ast.Name): local[gen.target.id]=item
                elif isinstance(gen.target,ast.Tuple):
                    for k,v in zip(gen.target.elts,item,strict=True): local[k.id]=v
                else: raise ValueError('binding')
                if all(walk(c,local) for c in gen.ifs): out.append(walk(n.elt,local))
            return out
        raise ValueError('unsupported syntax')
    if isinstance(tree,ast.GeneratorExp): raise ValueError('generator output')
    return walk(tree,inputs)

def cases():
    yield [0],[0],[0]
    yield [-3,1,1],[0,1,-2],[4,-1,0]
    rng=random.Random(730)
    for i in range(62):
        n=rng.randint(1,10)
        yield tuple([rng.randint(-8,8) for _ in range(n)] for _ in range(3))

def expected(x,p,g):
    return [sum(p)/len(p),max(g)-min(g),max(map(abs,x)),len([v for v in g if v<0]),
        list(map(operator.eq,x,p)).count(True),sum(v*v for v in g)/len(g),
        sum(map(abs,map(operator.sub,x,p))),[(a-b)*(a-b) for a,b in zip(x,p)],
        sorted(x),[v/10 for v in g],len([v for v in p if v<0])/len(p),x[:3]]

def score(i,answer):
    result=dict(answer=answer,passed=0)
    try:
        if len(answer)>512: raise ValueError('length')
        report=judge('def metric(x,p,g):\n    return '+answer)
        result.update(status=report.status,findings=[f.rule_id for f in report.findings])
        tree=ast.parse(answer,mode='eval').body
        if sum(1 for _ in ast.walk(tree))>80: raise ValueError('size')
        for x,p,g in cases():
            got=interpret(tree,dict(x=x,p=p,g=g))
            want=expected(x,p,g)[i]
            if isinstance(want,list):
                ok=isinstance(got,list) and len(got)==len(want) and all(math.isclose(a,b,abs_tol=1e-9) for a,b in zip(got,want))
            else: ok=math.isclose(got,want,abs_tol=1e-9)
            result['passed']+=int(ok)
    except (SyntaxError,ArithmeticError,ValueError,TypeError,LookupError,AttributeError,RecursionError) as e:
        result['error']=type(e).__name__
    result['accepted']=result['passed']==64 and result.get('status')=='completed'
    return result

if __name__=='__main__':
    for i,(_,expr) in enumerate(DEV): assert score(i,expr)['accepted'],expr
    for bad in ['p[0]','p.__class__','open("file")','1/0','2**1000','p*1000000','import os']:
        assert not score(0,bad)['accepted']
    print('All reference and rejection checks passed')

