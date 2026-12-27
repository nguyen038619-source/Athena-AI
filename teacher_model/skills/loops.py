"""PyTorch loop exercises. Code is analyzed as text only."""
import ast
from .repair import judge

def tasks():
    for model,opt,loader in [('model','optimizer','loader'),('net','opt','batches'),('classifier','adam','train_data'),('module','sgd','data')]:
        pre=f'Python statements only, no markdown. PyTorch {model}, optimizer {opt}, batches {loader} of (x,y), loss_fn. '
        loss=f'loss = loss_fn({model}(x), y)'
        clear=f'{opt}.zero_grad(set_to_none=True)'
        step=f'{opt}.step()'
        backward='loss.backward()'
        loop=f'for x, y in {loader}:'
        train=model+'.train()'
        basic=[clear,loss,backward,step]
        def block(lines): return [loop]+['    '+s for s in lines]
        examples=[
        ('One batch x,y. Clear grads to None, compute loss, backprop and step.',basic),
        ('Set train mode. Run one epoch, zero grads to None before each forward. Use loss.',[train]+block(basic)),
        ('One batch. Clear grads to None, compute loss, backprop, clip grad norm to 1.0 then step.',basic[:-1]+[f'torch.nn.utils.clip_grad_norm_({model}.parameters(), 1.0)',step]),
        ('Set eval mode, with torch.no_grad() assign predictions on x to logits.',[model+'.eval()','with torch.no_grad():',f'    logits = {model}(x)']),
        ('Compute loss for x,y. Backprop loss divided by 4 for accumulation, no step.',[loss,'(loss / 4).backward()']),
        ('Given loss and scaler, scale loss and backprop then scaler step and update.', ['scaler.scale(loss).backward()',f'scaler.step({opt})','scaler.update()']),
        ('Freeze all parameters using a loop with variable param and requires_grad assignment.',[f'for param in {model}.parameters():','    param.requires_grad = False']),
        ('Set train mode. Run an epoch with scheduler.step() after each optimizer step. Clear grads to None before forward, use loss.',[train]+block(basic+['scheduler.step()'])),
        ('With torch.no_grad() loop over batches and add loss.item() to total after computing loss.', ['with torch.no_grad():']+['    '+s for s in block([loss,'total += loss.item()'])]),
        ('One batch. Clear grads to None and compute loss. Use scaler to backprop, step and update.',[clear,loss,'scaler.scale(loss).backward()',f'scaler.step({opt})','scaler.update()']),
        ('Run an epoch. Clear grads to None before forward, use loss. Add loss.item() to total after each step.',block(basic+['total += loss.item()'])),
        ('One batch x,y. Clear grads to None, compute loss, backprop, step then scheduler.step().',basic+['scheduler.step()'])]
        for q,lines in examples:
            answer='\n'.join(lines)
            assert judge(answer).status=='completed'
            yield dict(prompt=pre+q,answer=answer,split='train')
    for q,a in TEST:
        yield dict(prompt=PREFIX+q,answer=a,split='development')

PREFIX='Python statements only, no markdown. PyTorch student, optimizer optim, batches stream of (x,y), loss_fn. '
TEST=[
('Set train mode then train one batch x,y with grads cleared to None before forward. Use loss.', 'student.train()\noptim.zero_grad(set_to_none=True)\nloss = loss_fn(student(x), y)\nloss.backward()\noptim.step()'),
('Set eval mode. With torch.no_grad() compute loss on x,y.', 'student.eval()\nwith torch.no_grad():\n    loss = loss_fn(student(x), y)'),
('Given loss, backprop, clip grad norm to 2.0 then step.', 'loss.backward()\ntorch.nn.utils.clip_grad_norm_(student.parameters(), 2.0)\noptim.step()'),
('Unfreeze all parameters using loop variable param and requires_grad assignment.', 'for param in student.parameters():\n    param.requires_grad = True'),
('Compute loss on x,y then backprop loss divided by 8, no step.', 'loss = loss_fn(student(x), y)\n(loss / 8).backward()'),
('Given loss and scaler, scale loss and backprop then scaler step and update. Clear grads to None last.', 'scaler.scale(loss).backward()\nscaler.step(optim)\nscaler.update()\noptim.zero_grad(set_to_none=True)'),
('Train one epoch clearing grads to None before each forward, use loss. Call scheduler.step() once after the loop.', 'for x, y in stream:\n    optim.zero_grad(set_to_none=True)\n    loss = loss_fn(student(x), y)\n    loss.backward()\n    optim.step()\nscheduler.step()'),
('Set eval mode, with torch.inference_mode() assign predictions on x to logits.', 'student.eval()\nwith torch.inference_mode():\n    logits = student(x)')]

