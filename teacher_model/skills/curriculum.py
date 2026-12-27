"""Owned exercises. x = targets, p = predictions, g = gradient."""
from .repair import judge
from training_lab.tool_network import compile_tool

TRAIN=[
('mean target','sum(x)/len(x)'),('largest prediction','max(p)'),('target range','max(x)-min(x)'),
('number of samples','len(x)'),('minimum absolute target','min(abs(a) for a in x)'),
('squared L2 norm of targets','sum(a*a for a in x)'),('L1 norm of predictions','sum(abs(b) for b in p)'),
('mean squared error','sum((a-b)**2 for a,b in zip(x,p))/len(x)'),
('mean absolute error','sum(abs(a-b) for a,b in zip(x,p))/len(x)'),
('maximum absolute error','max(abs(a-b) for a,b in zip(x,p))'),
('sum of residuals (target minus prediction)','sum(a-b for a,b in zip(x,p))'),
('classification accuracy for discrete labels','sum(a==b for a,b in zip(x,p))/len(x)'),
('number of incorrect classifications','sum(a!=b for a,b in zip(x,p))'),
('count of positive targets','sum(a>0 for a in x)'),
('count of zero predictions','sum(b==0 for b in p)'),
('dot product of targets and predictions','sum(a*b for a,b in zip(x,p))'),
('average prediction bias (prediction minus target)','sum(b-a for a,b in zip(x,p))/len(x)'),
('population variance of targets','sum((a-sum(x)/len(x))**2 for a in x)/len(x)'),
('first half of targets rounded down in length','x[:len(x)//2]'),
('last two predictions','p[-2:]'),('sorted predictions','sorted(p)'),
('unique target count','len(set(x))'),('gradient L2 norm','sum(a*a for a in g)**0.5'),
('largest absolute gradient','max(abs(a) for a in g)'),
('clipped gradient list in [-1,1]','[max(-1,min(1,a)) for a in g]'),
('gradient descent from weights p using g and step 0.01 as a list','[b-0.01*a for b,a in zip(p,g)]'),
('center targets by their mean as a list','[a-sum(x)/len(x) for a in x]'),
('list of residuals (target minus prediction)','[a-b for a,b in zip(x,p)]'),
('list of predictions thresholded to integers at >=0.5','[int(b>=0.5) for b in p]'),
('root mean squared error','(sum((a-b)**2 for a,b in zip(x,p))/len(x))**0.5'),
('fraction of predictions strictly above target','sum(b>a for a,b in zip(x,p))/len(x)'),
('sum of squared gradients','sum(a*a for a in g)'),
('list of positive targets in original order','[a for a in x if a>0]'),
('minimum prediction','min(p)'),('sum of squared errors','sum((a-b)**2 for a,b in zip(x,p))'),
('mean absolute gradient','sum(abs(a) for a in g)/len(g)')]
DEV=[('mean prediction','sum(p)/len(p)'),('gradient range','max(g)-min(g)'),
('largest absolute target','max(abs(a) for a in x)'),('count of negative gradients','sum(a<0 for a in g)'),
('number of correct classifications','sum(a==b for a,b in zip(x,p))'),
('mean squared gradient','sum(a*a for a in g)/len(g)'),
('sum of absolute errors','sum(abs(a-b) for a,b in zip(x,p))'),
('list of squared residuals','[(a-b)**2 for a,b in zip(x,p)]'),
('sorted targets','sorted(x)'),('list of gradients multiplied by 0.1','[a*0.1 for a in g]'),
('fraction of negative predictions','sum(b<0 for b in p)/len(p)'),
('first three targets','x[:3]')]
NAMES=[('x','p','g'),('labels','preds','grad'),('y','scores','grads'),
       ('truth','output','gradient'),('actual','estimate','deriv'),('targets','pred','delta')]
def exercise(task,names):
    import re
    title,expr=task
    mapping=dict(zip(('x','p','g'),names))
    answer=re.sub(r'\b[xpg]\b',lambda m:mapping[m.group()],expr)
    q='Python expression only, no imports or markdown. Nonempty equal-length numeric lists: targets %s, predictions %s, gradients %s. Compute '%names+title+'.'
    text='def metric('+','.join(names)+'):\n    return '+answer
    report=judge(text)
    assert report.status=='completed' and compile_tool(text)['compiled']
    return dict(prompt=q,answer=answer,names=names,task=title,findings=[f.rule_id for f in report.findings])
def rows():
    for split,tasks in [('train',TRAIN),('development',DEV)]:
        for task in tasks:
            for names in NAMES if split=='train' else NAMES[:1]:
                yield dict(split=split,**exercise(task,names))

