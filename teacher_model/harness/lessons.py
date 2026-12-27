"""Owned practice for the four skills, in three separate splits. No model wrote these and none of them is a test task.

train: what the student practices. check: decides after every round. confirm: used once, at the very end.
The right output for an exercise is its reference expression below, run by the bounded interpreter."""
import functools,hashlib,random
from training_lab.chat_tools import borrow,scoring
from .policy import SKILLS

SIZES=dict(check=12,confirm=6)  # Exercises per skill. Everything else is practice.
LISTS=[('targets','x'),('predictions','p'),('gradients','g')]
NAMES=[('x','p','g'),('labels','preds','grad'),('truth','output','gradient')]
# Skill of each original exercise by title, so that a new one can't land in the wrong group by position.
ORIGINAL={'gradients':('gradient L2 norm','largest absolute gradient','clipped gradient list in [-1,1]','gradient descent from weights p using g and step 0.01 as a list',
                       'sum of squared gradients','mean absolute gradient','gradient range','count of negative gradients','mean squared gradient','list of gradients multiplied by 0.1'),
          'errors':('mean squared error','mean absolute error','maximum absolute error','sum of residuals (target minus prediction)','average prediction bias (prediction minus target)',
                    'list of residuals (target minus prediction)','root mean squared error','sum of squared errors','sum of absolute errors','list of squared residuals'),
          'classification':('classification accuracy for discrete labels','number of incorrect classifications','count of positive targets','count of zero predictions',
                            'list of predictions thresholded to integers at >=0.5','fraction of predictions strictly above target','number of correct classifications','fraction of negative predictions')}

def one_list(name,v):
    """The same operations for each list, so the student has to read which list is asked for."""
    skill='gradients' if v=='g' else 'statistics'
    mean=f'sum({v})/len({v})'
    for title,code in [
        (f'mean of the {name}',mean),(f'sum of the {name}',f'sum({v})'),(f'largest of the {name}',f'max({v})'),(f'smallest of the {name}',f'min({v})'),
        (f'range of the {name} (largest minus smallest)',f'max({v})-min({v})'),(f'midpoint between the largest and smallest of the {name}',f'(max({v})+min({v}))/2'),
        (f'mean absolute value of the {name}',f'sum(abs(a) for a in {v})/len({v})'),(f'sum of absolute values of the {name}',f'sum(abs(a) for a in {v})'),
        (f'largest absolute value of the {name}',f'max(abs(a) for a in {v})'),(f'smallest absolute value of the {name}',f'min(abs(a) for a in {v})'),
        (f'sum of squares of the {name}',f'sum(a*a for a in {v})'),(f'mean square of the {name}',f'sum(a*a for a in {v})/len({v})'),
        (f'L2 norm of the {name}',f'sum(a*a for a in {v})**0.5'),(f'root mean square of the {name}',f'(sum(a*a for a in {v})/len({v}))**0.5'),
        (f'population variance of the {name}',f'sum((a-{mean})**2 for a in {v})/len({v})'),
        (f'population standard deviation of the {name}',f'(sum((a-{mean})**2 for a in {v})/len({v}))**0.5'),
        (f'list of absolute values of the {name}',f'[abs(a) for a in {v}]'),(f'list of squares of the {name}',f'[a*a for a in {v}]'),
        (f'list of the {name} with opposite signs',f'[-a for a in {v}]'),(f'list of the {name} in reverse order',f'{v}[::-1]'),
        (f'list of the {name} minus their mean',f'[a-{mean} for a in {v}]'),
        (f'{name} sorted from smallest to largest',f'sorted({v})'),(f'{name} sorted from largest to smallest',f'sorted({v})[::-1]'),
        (f'first three of the {name}',f'{v}[:3]'),(f'last three of the {name}',f'{v}[-3:]'),(f'first two of the {name}',f'{v}[:2]'),
        (f'first one of the {name}',f'{v}[0]'),(f'last one of the {name}',f'{v}[-1]'),(f'every second value of the {name}, starting with the first',f'{v}[::2]')]:
        yield skill,title,code
    if v!='g': yield skill,f'{name} from the middle position to the end, with the position rounded down',f'{v}[len({v})//2:]'
    # Signs and thresholds are the classification operations, except on gradients.
    skill='gradients' if v=='g' else 'classification'
    for title,test in [('positive','a>0'),('negative','a<0'),('zero','a==0'),('nonzero','a!=0')]:
        yield skill,f'count of {title} {name}',f'sum({test} for a in {v})'
        yield skill,f'fraction of {title} {name}',f'sum({test} for a in {v})/len({v})'
    yield skill,f'list of positive {name} in their original order',f'[a for a in {v} if a>0]'
    yield skill,f'list of negative {name} in their original order',f'[a for a in {v} if a<0]'
    if v!='g':
        for limit in (1,2,3):
            yield skill,f'count of {name} that are at least {limit}',f'sum(a>={limit} for a in {v})'
            yield skill,f'list with 1 for each of the {name} above {limit} and 0 for the others',f'[int(a>{limit}) for a in {v}]'
        yield skill,f'list with 1 for each of the {name} that is positive and 0 for the others',f'[int(a>0) for a in {v}]'
        yield skill,f'list with 1 for each of the {name} that is at least 0.5 and 0 for the others',f'[int(a>=0.5) for a in {v}]'
    for limit in (1,2,3,5):
        kind='gradients' if v=='g' else 'statistics'
        yield kind,f'list of {name} clipped to [-{limit},{limit}]',f'[max(-{limit},min({limit},a)) for a in {v}]'

def gradient_steps():
    for name,v in LISTS[:2]:
        for rate in ('0.1','0.01','0.5'):
            yield f'list of gradient descent updates of the {name} with step {rate}',f'[b-{rate}*a for b,a in zip({v},g)]'
        yield f'list of gradient ascent updates of the {name} with step 0.1',f'[b+0.1*a for b,a in zip({v},g)]'
        yield f'sum of gradients times {name} elementwise',f'sum(a*b for a,b in zip(g,{v}))'
        yield f'list of gradients times {name} elementwise',f'[a*b for a,b in zip(g,{v})]'
        yield f'mean of gradients times {name} elementwise',f'sum(a*b for a,b in zip(g,{v}))/len(g)'
        yield f'list of gradients plus 0.1 times the {name} (weight decay)',f'[a+0.1*b for a,b in zip(g,{v})]'
    for scale in ('0.01','0.5','2','10'): yield f'list of gradients multiplied by {scale}',f'[a*{scale} for a in g]'
    for limit in (1,2,4): yield f'count of gradients whose absolute value is above {limit}',f'sum(abs(a)>{limit} for a in g)'
    yield 'gradients divided by one plus their L2 norm as a list','[a/(1+sum(b*b for b in g)**0.5) for a in g]'
    yield 'list of gradient signs as -1, 0 or 1','[(a>0)-(a<0) for a in g]'
    yield 'list of gradients with negative values replaced by 0','[max(0,a) for a in g]'

def error_measures():
    for title,item in [('residuals (target minus prediction)','a-b'),('prediction errors (prediction minus target)','b-a')]:
        for what,code in [(f'largest of the {title}',f'max({item} for a,b in zip(x,p))'),(f'smallest of the {title}',f'min({item} for a,b in zip(x,p))'),
                          (f'mean of the {title}',f'sum({item} for a,b in zip(x,p))/len(x)'),(f'sum of the {title}',f'sum({item} for a,b in zip(x,p))'),
                          (f'list of the {title}',f'[{item} for a,b in zip(x,p)]'),(f'list of half the {title}',f'[({item})/2 for a,b in zip(x,p)]'),
                          (f'last two of the {title} as a list',f'[{item} for a,b in zip(x,p)][-2:]'),(f'sorted list of the {title}',f'sorted({item} for a,b in zip(x,p))'),
                          (f'list of the {title} clipped to [-1,1]',f'[max(-1,min(1,{item})) for a,b in zip(x,p)]'),
                          (f'list of the {title} with negative values replaced by 0',f'[max(0,{item}) for a,b in zip(x,p)]')]: yield what,code
    gap='abs(a-b)'
    yield from [('smallest absolute error',f'min({gap} for a,b in zip(x,p))'),('list of absolute errors',f'[{gap} for a,b in zip(x,p)]'),
                ('sorted list of absolute errors',f'sorted({gap} for a,b in zip(x,p))'),('largest squared error','max((a-b)**2 for a,b in zip(x,p))'),
                ('smallest squared error','min((a-b)**2 for a,b in zip(x,p))'),('half of the sum of squared errors','sum((a-b)**2 for a,b in zip(x,p))/2'),
                ('half of the mean squared error','sum((a-b)**2 for a,b in zip(x,p))/len(x)/2'),('square root of the sum of squared errors','sum((a-b)**2 for a,b in zip(x,p))**0.5'),
                ('mean absolute error with every error capped at 1',f'sum(min(1,{gap}) for a,b in zip(x,p))/len(x)'),
                ('total amount by which predictions exceed targets','sum(max(0,b-a) for a,b in zip(x,p))'),
                ('total amount by which predictions fall below targets','sum(max(0,a-b) for a,b in zip(x,p))'),
                ('mean amount by which predictions exceed targets, counting 0 when they do not','sum(max(0,b-a) for a,b in zip(x,p))/len(x)'),
                ('absolute difference between the mean target and the mean prediction','abs(sum(x)/len(x)-sum(p)/len(p))'),
                ('squared difference between the mean target and the mean prediction','(sum(x)/len(x)-sum(p)/len(p))**2'),
                ('absolute error of the first sample','abs(x[0]-p[0])'),('absolute error of the last sample','abs(x[-1]-p[-1])'),('squared error of the first sample','(x[0]-p[0])**2'),
                ('error range (largest residual minus smallest residual)','max(a-b for a,b in zip(x,p))-min(a-b for a,b in zip(x,p))')]
    for limit in (1,2,5):
        yield f'count of absolute errors above {limit}',f'sum({gap}>{limit} for a,b in zip(x,p))'
        yield f'fraction of absolute errors that are at most {limit}',f'sum({gap}<={limit} for a,b in zip(x,p))/len(x)'
    for scale in ('0.1','2'): yield f'list of squared errors multiplied by {scale}',f'[{scale}*(a-b)**2 for a,b in zip(x,p)]'

def comparisons():
    pairs='for a,b in zip(x,p)'
    yield from [('fraction of incorrect classifications',f'sum(a!=b {pairs})/len(x)'),('list with 1 where prediction equals target and 0 elsewhere',f'[int(a==b) {pairs}]'),
                ('list with 1 where prediction differs from target and 0 elsewhere',f'[int(a!=b) {pairs}]'),('number of predictions less than target',f'sum(b<a {pairs})'),
                ('fraction of predictions strictly below target',f'sum(b<a {pairs})/len(x)'),('number of predictions at least as large as target',f'sum(b>=a {pairs})'),
                ('number of predictions at most as large as target',f'sum(b<=a {pairs})'),('list with 1 where prediction is greater than target and 0 elsewhere',f'[int(b>a) {pairs}]'),
                ('list with 1 where prediction is less than target and 0 elsewhere',f'[int(b<a) {pairs}]'),('list of targets that were predicted exactly',f'[a {pairs} if a==b]'),
                ('list of targets that were predicted wrongly',f'[a {pairs} if a!=b]'),('list of predictions that differ from their target',f'[b {pairs} if a!=b]'),
                ('count of samples where target and prediction are both positive',f'sum(a>0 {pairs} if b>0)'),('count of samples where target and prediction are both negative',f'sum(a<0 {pairs} if b<0)'),
                ('count of positive targets whose prediction is not positive',f'sum(a>0 {pairs} if b<=0)'),('count of positive predictions whose target is not positive',f'sum(b>0 {pairs} if a<=0)'),
                ('count of samples where target and prediction have opposite signs',f'sum(a*b<0 {pairs})'),('fraction of samples where target and prediction have opposite signs',f'sum(a*b<0 {pairs})/len(x)')]

def two_lists():
    yield from [('list of targets times predictions elementwise','[a*b for a,b in zip(x,p)]'),('mean of targets times predictions elementwise','sum(a*b for a,b in zip(x,p))/len(x)'),
                ('list of targets plus predictions elementwise','[a+b for a,b in zip(x,p)]'),('list of averages of each target and its prediction','[(a+b)/2 for a,b in zip(x,p)]'),
                ('list of the larger of each target and its prediction','[max(a,b) for a,b in zip(x,p)]'),('list of the smaller of each target and its prediction','[min(a,b) for a,b in zip(x,p)]'),
                ('sum of all targets and all predictions','sum(x)+sum(p)'),('larger of the largest target and the largest prediction','max(max(x),max(p))')]

def everything():
    trusted=borrow('skills/curriculum.py',('TRAIN','DEV'),{})
    skill={title:name for name,titles in ORIGINAL.items() for title in titles}
    for split,rows in (('train',trusted['TRAIN']),('check',trusted['DEV'])):
        for title,code in rows: yield split,skill.get(title,'statistics'),title,code
    for name,v in LISTS:
        for row in one_list(name,v): yield (None,*row)
    for name,rows in (('gradients',gradient_steps()),('errors',error_measures()),('classification',comparisons()),('statistics',two_lists())):
        for title,code in rows: yield None,name,title,code

@functools.cache
def probes():
    """Random rows that tell two different formulas apart. The longest rows also prove that an answer fits the interpreter's budget."""
    rng,rows=random.Random(5150),[([0],[0],[0]),([2,-1,0,5],[-2,0,3,5],[3,-5,0,1])]
    for i in range(70):
        n=15 if i%10==0 else rng.randint(1,15)
        rows.append(tuple([rng.randint(-12,12)/(1 if i%2 else 4) for _ in range(n)] for _ in range(3)))
    return rows

def outputs(code):
    """What an expression returns on every probe, or None if it isn't a valid bounded expression."""
    kit=scoring()
    def plain(v):
        if isinstance(v,list): return tuple(plain(a) for a in v)
        return round(float(kit['number'](v)),7)+0.0
    try:
        tree=kit['parse'](code)
        return tuple(plain(kit['interpret'](tree,dict(zip('xpg',row)))) for row in probes())
    except (ArithmeticError,ValueError,TypeError,LookupError,AttributeError,SyntaxError,RecursionError): return None

def test_outputs():
    kit,columns=scoring(),[]
    for row in probes(): columns.append(kit['answers'](*row))
    def plain(v): return tuple(map(plain,v)) if isinstance(v,(list,tuple)) else round(float(v),7)+0.0
    return {tuple(plain(row[i]) for row in columns) for i in range(len(kit['NEW']))}

@functools.cache
def library():
    """Screen every exercise by title and behaviour, then split them the same way every time."""
    kit=scoring()
    titles={t.lower() for t in kit['NEW']}
    seen,rows=test_outputs(),[]
    for split,skill,title,code in everything():
        made=outputs(code)
        if made is None or made in seen or title.lower() in titles: continue
        seen.add(made); titles.add(title.lower())
        rows.append(dict(split=split,skill=skill,task=title,answer=code))
    # Lowest hash first: nobody picked which exercises measure the student.
    order=sorted((r for r in rows if r['split'] is None),key=lambda r:hashlib.sha256(r['task'].encode()).digest())
    for split,size in SIZES.items():
        for skill in SKILLS:
            need=size-sum(r['split']==split and r['skill']==skill for r in rows)
            for row in [r for r in order if r['split'] is None and r['skill']==skill][:max(0,need)]: row['split']=split
    for row in order: row['split']=row['split'] or 'train'
    return rows

def exercises(split):
    if split not in ('train','check','confirm'): raise ValueError('UNKNOWN_SPLIT')
    return [{key:r[key] for key in ('task','answer','skill')} for r in library() if r['split']==split]
