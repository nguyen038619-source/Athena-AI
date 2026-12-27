"""Optional identifier normalization for the fixed Athena snippet interface."""
import ast,json
from training_lab.formatting import unfence
from .repair import ROOT,judge
ALIASES=dict(model='student',net='student',module='student',classifier='student',
             optimizer='optim',opt='optim',sgd='optim',adam='optim',loader='stream',batches='stream',train_data='stream')
def bind(raw):
    tree=ast.parse(unfence(raw).strip())
    used={n.id for n in ast.walk(tree) if isinstance(n,ast.Name)}
    renamed=[ALIASES.get(name,name) for name in used]
    if len(set(renamed))!=len(used): raise ValueError('ambiguous binding')
    for n in ast.walk(tree):
        if isinstance(n,ast.Name) and n.id in ALIASES:
            if not isinstance(n.ctx,ast.Load): raise ValueError('assignment')
            n.id=ALIASES[n.id]
    return ast.unparse(tree)

def main():
    out={}
    for mode in ('base','contrast','loop_head'):
        rows=json.loads((ROOT/('loops_'+mode+'.json')).read_text())['rows']
        scores=[]
        for r in rows:
            try:
                code=bind(r['raw'])
                matched=judge(code).status=='completed' and ast.dump(ast.parse(code))==ast.dump(ast.parse(r['reference']))
            except (SyntaxError,ValueError): code=None; matched=False
            scores.append(dict(code=code,matched=matched))
        out[mode]=dict(matches=sum(s['matched'] for s in scores),rows=scores)
        print(mode,out[mode]['matches'])
    (ROOT/'bindings.json').write_text(json.dumps(out,indent=2))
if __name__=='__main__': main()

