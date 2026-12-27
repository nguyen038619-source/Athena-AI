"""Preview the skill a goal requests protecting. No automatic training or promotion."""
import sys,hashlib,tempfile
from pathlib import Path
from .replay_fit import SHA,ROOT,export,choose,Llama,np
from .policy import SKILLS

def predict(path,goal):
    if not 1<=len(goal.strip())<=300: raise ValueError('Invalid goal length')
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA: raise ValueError('Wrong teacher')
    with tempfile.TemporaryDirectory() as tmp:
        adapter=Path(tmp)/'replay.gguf'
        with np.load(ROOT/'replay.npz') as d: export(adapter,d,True)
        m=Llama(model_path=path,lora_path=str(adapter),n_ctx=1024,n_threads=10,n_threads_batch=12,verbose=False)
        try: return dict(zip('ABCDE',SKILLS+['none']))[choose(m,goal)]
        finally: m.close()
if __name__=='__main__': print(predict(*sys.argv[1:]))

