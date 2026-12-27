"""Separate student repair experiment with hand-checked arithmetic programs."""
import hashlib, json, sys
from pathlib import Path
from llama_cpp import Llama, LLAMA_POOLING_TYPE_LAST
from training_lab.tool_network import train_network, CompilerNetwork, solve
from training_lab.formatting import CODE_INSTRUCTION

ROOT = Path(__file__).parent
SHA = '1d9614638d18024d0fbb36575a15f1302a3adf044df10345688ec4f6e1c4ff32'

class Student:
    def __init__(self,path):
        with open(path,'rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=SHA:
                raise ValueError("Wrong student")
        options = dict(model_path=path,n_ctx=1024,n_batch=1024,n_threads=8,n_threads_batch=10,verbose=False)
        self.encoder = Llama(**options,embedding=True,pooling_type=LLAMA_POOLING_TYPE_LAST)
        self.decoder = Llama(**options)

    def prompt(self,q):
        return '<|im_start|>user\n'+q+'\n'+CODE_INSTRUCTION+'<|im_end|>\n<|im_start|>assistant\n'

    def hidden(self,q,code):
        return self.encoder.embed(self.prompt(q)+code,normalize=False)

    def __call__(self,q):
        return self.decoder(self.prompt(q),max_tokens=128,temperature=0,stop=['<|im_end|>'])['choices'][0]['text']

def examples():
    for i,(task,expr) in enumerate([
        ('double it','n*2'),('negate it','-n'),('add seven','n+7'),
        ('subtract three','n-3'),('square it','n*n'),('take its absolute value','abs(n)'),
        ('cube it','n**3'),('take its remainder modulo five','n%5'),
        ('calculate its fourth power','n**4'),('divide it by two rounding down','n//2')]):
        yield dict(prompt='Read an integer, '+task+' and print the result.',
                   answer='n=int(input())\nprint('+expr+')\n',split='train' if i<8 else 'validation')

if __name__=='__main__':
    student = Student(sys.argv[1])
    network, report = train_network(list(examples()),student.hidden,seed=42)
    weights = ROOT/'repair.json'
    weights.write_text(json.dumps(network.save()))
    loaded = CompilerNetwork.load(json.loads(weights.read_text()))
    code,trace = solve(student,loaded,report['decides'],'Read an integer and print its successor.')
    report['smoke_trace'] = trace
    report['generated_unexecuted'] = code
    (ROOT/'repair_metrics.json').write_text(json.dumps(report,indent=2))
    print(report)

