"""Interactive local launcher, run from repository root with python -m teacher_model.harness.ask."""
from pathlib import Path
import sys,datetime
from training_lab.cli import main

def ask():
    root=Path(__file__).resolve().parents[2]
    paths=[]
    for role,size in [('teacher','7b'),('student','0.5b')]:
        name='qwen2.5-coder-'+size+'-instruct-q4_k_m.gguf'
        path=next((p/name for p in (root,root.parent) if (p/name).is_file()),None)
        if path is None and role=='teacher': print('To download the teacher first, run: python3 -m training_lab get-teacher')
        if path is None: path=Path(input('Path to '+name+' > ').strip().strip('"'))
        if not path.is_file(): raise SystemExit('Missing '+role+' base')
        paths.extend(['--'+role,str(path)])
    print('Athena trains Python expressions for gradients, prediction errors, classification and statistics.')
    goal=input('What should the coding student learn? > ').strip()
    mode=input('Choose plan, train, twice or improve (default plan) > ').strip().lower() or 'plan'
    if mode not in ('plan','train','twice','improve'): raise SystemExit('Unknown mode')
    out=root/'runs'/datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    print('Saving results in',out,flush=True)
    args=['teach',*paths,'--goal',goal,'--output',str(out)]
    if mode!='plan': args.append('--train')
    if mode=='twice': args.append('--second-pass')
    if mode=='improve': args.append('--improve')
    return main(args)
if __name__=='__main__': sys.exit(ask())

