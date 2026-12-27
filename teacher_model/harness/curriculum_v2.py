"""Supplemental policy supervision. Vary denominators and distinguish goals from feedback."""
from .policy import SKILLS,lesson
GROUPS=[
['Implement gradient descent','Learn backprop gradient magnitudes','Bound exploding gradients','Practice a weight update','Use derivatives to change weights','Help me lower the model weights by lr times g','Rescale a gradient vector','Optimize clipping for SGD','Implement L2 gradient length','Update the network from derivatives'],
['Train on regression loss','Compare predictions to targets with RMSE','Learn absolute prediction discrepancy','Teach residual math','Implement loss functions','Model error on continuous outputs','Minimize squared deviations from labels','Mean absolute loss for regression','Learn prediction bias','Help the student write MSE'],
['Train a label agreement metric','Calculate hit rate for classifiers','Threshold outputs into classes','Learn correct label counts','Binary classification metrics','Practice discrete prediction matches','Measure model accuracy on categories','Teach incorrect label counts','Compute class predictions','Train decision threshold expressions'],
['Learn sample spread','Analyze distribution summaries','Train on average and variance','Teach aggregate statistics','Compute ranges and extrema','Learn list medians and means','Sort numerical observations','Find smallest sample','Count distinct observations','Practice population variance'],
['Mix every available topic uniformly','Equal sampling across all skills','Spend the same effort per subject','I want balanced practice','Cover each supported category equally','No preference and equal weights','Give each subject identical weight','Use a uniform curriculum','Sample all categories evenly','Give balanced coverage'],
['Write me a letter','Build a 3D renderer','Learn speech recognition','Create a music playlist','Translate to French','Train a self driving car','Design a website','Draw flowers','Train an image model','Make a recipe']]
AUTO=['Work on the lowest success fraction','Adapt to these development scores','Focus on the area that struggles most','Train whichever topic needs help','Improve the weakest category','Use the baseline to pick a topic','Target the lowest proportion correct','Choose the worst performing group','Prioritize the biggest skill gap']
def counts(i):
    ratios=[(0,2),(1,3),(3,4),(4,5)] if i%2==0 else [(1,5),(1,2),(2,3),(5,6)]
    return {k:list(ratios[(j-i)%4]) for j,k in enumerate(SKILLS)}
def extra():
    for i in range(10):
        c=counts(i)
        for j,group in enumerate(GROUPS):
            focus=(SKILLS+['balanced','unsupported'])[j]
            yield lesson(group[i],c,focus,j>=4 or c[focus][0]*2<c[focus][1])
    for i in range(4):
        c=counts(i)
        for goal in AUTO: yield lesson(goal,c,SKILLS[i],True)

