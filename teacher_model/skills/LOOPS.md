# Training-loop adapter experiment

Keep contrast.npz for formulas. The optional loop_head.npz is a separate rank-32 output adapter for short PyTorch snippets. No controller promotion or student updates. The transformer stayed frozen. Training used 12 patterns with four naming variants, 1,378 assistant tokens, 547 vocabulary rows and 220 Adam steps. The extra rows include common competing tokens mined from training prefixes. The model fit all training tokens in that restricted vocabulary.

All three models matched zero of eight development syntax trees under greedy decoding with a 64-token limit and Markdown fence removal. CodeJudge static analysis completed for five of eight new answers. After inspecting development outputs, an optional variable mapping improved matches to 3/8 for this adapter and 0/8 for base and contrast. This mapping is specific to the fixed snippet interface. Exact matching can reject equivalent code. No PyTorch execution took place. Formula retention fell to 2/12 compared with 8/12 for contrast. No evidence of general training competence.

From the Athena root with the parent environment and CodeJudge/src on PYTHONPATH, set $base to the original GGUF path. To produce a draft for review use

```powershell
python -m teacher_model.skills.loop_eval $base loop_head "Compute loss on x,y then backprop loss divided by 8, no step."
```

The interface expects student, optim, stream, loss_fn, x and y. The draft command normalizes identifiers and checks syntax. Inspect before use. Replay in a scratch checkout using

```powershell
python -m teacher_model.skills.loop_collect collect $base loops.npz
python -m teacher_model.skills.mine $base loops.npz loophard.npz
python -m teacher_model.skills.fit loophard.npz loop_head
python -m teacher_model.skills.loop_eval $base base
python -m teacher_model.skills.loop_eval $base contrast
python -m teacher_model.skills.loop_eval $base loop_head
python -m teacher_model.skills.bindings
python -m teacher_model.skills.retention $base
```

