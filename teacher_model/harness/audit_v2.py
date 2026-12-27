"""Additional post-development prompts, kept separate from the paired comparison."""
import sys
from . import evaluate_v2 as bench
from .policy import SKILLS

def audit():
    examples=[
        ('gradients','Code a Python expression to cap each gradient at a given limit'),
        ('classification','I need code that compares two lists of class IDs and counts matches'),
        ('errors','Can we train on differences between regression forecasts and observations?'),
        ('statistics','Help the student compute the population mean of the training samples'),
        ('balanced','Give all the options exactly the same share of practice'),
        ('unsupported','Create a movie trailer for my school')]
    for k,goal in examples:
        yield 'direct',goal,{s:[3,5] for s in SKILLS},k
    for i,k in enumerate(SKILLS):
        yield 'feedback','Base the next lesson on the topic with the smallest success percentage',{s:([3,10] if s==k else [2,5]) for s in SKILLS},k
    yield 'feedback','Pick our weak point from the last report',{s:[0,2] for s in SKILLS},'balanced'
    yield 'feedback','Use the test results to choose what needs the most work',dict(zip(SKILLS,[[3,7],[0,2],[1,5],[1,2]])),'errors'
if __name__=='__main__':
    bench.cases=audit
    bench.main(sys.argv[1],'adaptive','audit')

