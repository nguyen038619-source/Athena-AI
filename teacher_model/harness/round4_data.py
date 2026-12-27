"""Additional teacher examples. Test wording and aliases are excluded from training."""
from .retention_data import question,CODES
TRAIN=[
('gradient clipping','loss calculation','classification accuracy','sample averages'),
('weight updates','prediction errors','class thresholds','population variance'),
('gradient scaling','regression losses','label agreement','summary statistics')]
PATTERNS=[
'Work on {y}; leave {x} alone.',
'Get {y} right without reducing proficiency at {x}.',
'Our priority is {y}. We cannot afford to lose {x}.',
'Make progress on {y} while keeping {x} as good as before.',
'{x} is a strength. Preserve it when training {y}.',
'Do not let {x} get worse during lessons on {y}.',
'Hold {x} steady and boost {y}.',
'Keep {x} unchanged. Retrain {y}.']
def more():
    for names in TRAIN:
        for i,x in enumerate(names):
            for j,y in enumerate(names):
                if i==j: continue
                for pattern in PATTERNS:
                    yield dict(prompt=question(pattern.format(x=x,y=y)),answer=CODES[i],split='train')
            for p in ['Practice both {} and {}.','Study {} then move on to {}.','I need help with {} and {}.','Start by coding {} and also cover {}.']:
                yield dict(prompt=question(p.format(x,names[(i+1)%4])),answer='E',split='train')

def final_cases():
    names=['gradient norms','absolute error','classifier precision','descriptive stats']
    for i,x in enumerate(names):
        for j,y in enumerate(names):
            if i==j: continue
            for p in ['While you improve {y}, avoid a drop in {x}.','My {x} results must stay at least as good after learning {y}.','We already handle {x} well. Keep that ability as we tackle {y}.']:
                yield p.format(x=x,y=y),CODES[i]
        for p in ['Give me exercises in {}.','Can you tune the student for {}?','Cover {} as well as the other topics.']:
            yield p.format(x),'E'

