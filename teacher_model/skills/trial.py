"""Fresh task set. Select the first answer passing public examples, then measure independently."""
import ast,sys,json,hashlib,random,math
from llama_cpp import Llama
from training_lab.formatting import unfence
from .run import export,generate,ROOT,SHA
from .check import interpret,judge
from .curriculum import DEV

NEW=['mean absolute target','minimum gradient','prediction range','sum of squared predictions',
     'count of zero targets','list of prediction minus target errors','list of gradients clipped to [-2,2]',
     'fraction of positive gradients','last three predictions','largest absolute prediction',
     'sum of gradients times predictions elementwise (dot product)','number of predictions greater than target']
def answers(x,p,g):
    n=len(x)
    return [sum(map(abs,x))/n,min(g),max(p)-min(p),sum(b*b for b in p),x.count(0),
        [p[i]-x[i] for i in range(n)],[min(2,max(-2,v)) for v in g],len([v for v in g if v>0])/n,
        p[-3:],max(map(abs,p)),sum(g[i]*p[i] for i in range(n)),sum(p[i]>x[i] for i in range(n))]
def prompt(title):
    return 'Python expression only, no imports or markdown. Nonempty equal-length numeric lists: targets x, predictions p, gradients g. Compute '+title+'.'
def load(path,mode):
    adapter=None
    if mode!='base':
        adapter=str(ROOT/(mode+'.gguf'))
        export(adapter,mode)
    return Llama(model_path=path,n_ctx=512,n_threads=10,n_threads_batch=12,lora_path=adapter,verbose=False)
def generate_set(path):
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA: raise ValueError('Wrong model')
    for mode in ['base','contrast','coding']:
        m=load(path,mode)
        rows=[generate(m,prompt(task)) for task in NEW]
        (ROOT/('trial_'+mode+'.json')).write_text(json.dumps(rows,indent=2))
        m.close()
        print(mode,flush=True)
if __name__=='__main__': generate_set(sys.argv[1])

