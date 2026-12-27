"""Training and independent wording probes for the teacher's replay choice."""
from .policy import SKILLS
ALIASES=[['gradient norms','gradient clipping','SGD updates','derivatives','gradient scaling','optimizer steps'],
 ['loss formulas','regression errors','residuals','squared errors','mean absolute error','prediction loss'],
 ['classification accuracy','class labels','thresholding','label matches','binary classification','class prediction'],
 ['summary statistics','numeric averages','variance','distribution summaries','means','list extrema']]
CODES='ABCD'
def question(goal):
    return ('You are Athena supervising a coding student. Identify the skill that must be preserved during training. Return one letter only. A gradients, B prediction errors and losses, C classification, D statistics, E no explicit protection request. Goal: '+goal)
def examples():
    for i in range(4):
        for j in range(6):
            x=ALIASES[i][j]; y=ALIASES[(i+1+j%3)%4][(j+2)%6]
            for goal in [f'Improve {y} but keep {x} working.',f'Preserve {x} while learning {y}.',f'Do not regress on {x}. Focus on {y}.']:
                yield dict(prompt=question(goal),answer=CODES[i],split='train')
            yield dict(prompt=question(f'Train the student on {x}.'),answer='E',split='train')
def probes():
    names=['gradient computation','regression loss','classifier accuracy','sample statistics']
    for i,name in enumerate(names):
        other=names[(i+2)%4]
        for text in [f'Get better at {other} without sacrificing {name}.',f'Keep our {name} scores steady as we train {other}.',f'Practice {other}. Protect {name} from forgetting.']:
            yield text,CODES[i]
        yield f'Make the model better at {name}.','E'


def paired():
    for i in range(4):
        for j in range(4):
            if i==j: continue
            for t in range(4):
                keep=ALIASES[i][t]
                learn=ALIASES[j][t+1]
                for text in [f'Learn {learn} without losing {keep}.',f'Improve {learn} while retaining {keep}.']:
                    yield dict(prompt=question(text),answer=CODES[i],split='train')

def varied():
    names=['gradient magnitude','residual loss','classifier scoring','descriptive statistics']
    for i,keep in enumerate(names):
        for j,learn in enumerate(names):
            if i==j: continue
            for t in [f'Focus on {learn}. Avoid damaging {keep}.',
                      f'Add {learn} to the curriculum. Retain the gains in {keep}.',
                      f'Our {keep} ability matters. Maintain it while adding {learn}.',
                      f'Protect {keep}, and only then tackle {learn}.',
                      f'Prioritize {learn}, but the prior score for {keep} must be maintained.',
                      f'{learn} needs improvement, but do not forget {keep}.']:
                yield dict(prompt=question(t),answer=CODES[i],split='train')
        for phrase in ['Let us cover','Improve','I would like to learn','Work on','Spend time training','Can you help me with','Teach the model','Run a lesson on','Start practicing','Only focus on','Learn','Practice']:
            yield dict(prompt=question(phrase+' '+keep+'.'),answer='E',split='train')
