"""Train and use a restricted output-layer adapter for Athena."""
import hashlib, json, sys
from pathlib import Path
import numpy as np
import gguf
from llama_cpp import Llama, LLAMA_POOLING_TYPE_LAST
from training_lab.dataset_fixtures import controller_cases, ACTION
from training_lab.data_science import recommend, check_choices

ROOT = Path(__file__).parent
SHA = "509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c"
LABELS = ["approve", "reject", "request_evidence"]

class Teacher:
    def __init__(self, path):
        with open(path,'rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=SHA:
                raise ValueError("Wrong base")
        self.model = Llama(model_path=path, embedding=True, pooling_type=LLAMA_POOLING_TYPE_LAST,
                           n_ctx=512, n_batch=512, n_threads=10, n_threads_batch=12, verbose=False)
        ids = [self.model.tokenize(c.encode(),add_bos=False) for c in 'ABC']
        assert all(len(i)==1 for i in ids)
        t = next(t for t in gguf.GGUFReader(path).tensors if t.name=='output.weight')
        self.W = gguf.dequantize(t.data[np.ravel(ids)],t.tensor_type)

    def features(self, facts):
        prompt = ('<|im_start|>user\nReview ML training evidence. A approve bounded training, '
                  'B reject unsafe or invalid plan, C request missing evidence. Return one letter.\n'
                  + json.dumps(facts,sort_keys=True,separators=(',',':'))+'<|im_end|>\n<|im_start|>assistant\n')
        if len(self.model.tokenize(prompt.encode()))>510:
            raise ValueError("Evidence too long")
        return np.asarray(self.model.embed(prompt,normalize=False),dtype=np.float64).reshape(3584)

    def predict(self, facts):
        x = self.features(facts)
        d = np.load(ROOT/'decision.npz',allow_pickle=False)
        return LABELS[int(np.argmax(self.W@x + d['B']@(d['A']@x)))]

def collect(model, dest):
    rows = [r for r in controller_cases() if r['split'] in ('train','development')]
    X = []
    for i,r in enumerate(rows):
        X.append(model.features(r['scenario']['facts']))
        print(i+1, flush=True)
    np.savez(dest,X=X,W=model.W,y=[LABELS.index(r['expected_decision']) for r in rows],
             train=[r['split']=='train' for r in rows])

if __name__=='__main__' and sys.argv[1]=='collect':
    collect(Teacher(sys.argv[2]),sys.argv[3])

