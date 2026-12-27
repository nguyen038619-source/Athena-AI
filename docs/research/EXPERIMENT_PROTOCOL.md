# Training Lab experiment protocol

1. Register a locally authorized, unchanged base checkpoint and record its file
   fingerprint, provenance and reviewed license. Register a separate teacher if
   available. Default behavior is a labeled manual fixed-plan proposal.
2. Supply a version 1 dataset with `records`. Each record declares `id`, `family`,
   `split` (`train` or `validation`), `prompt`, `answer`, `license`,
   `source_revision`, `verified: true`, `training_eligible: true` and `skill_ids`.
   Empirical PEFT records also require `verification_report`, relative to the
   dataset directory. Its CodeJudge report must validate, have a matching answer
   source hash and independently accepted tests. Operator declarations and report
   files are trusted inputs, not automatically authenticated provenance.
3. Supply the protected evaluation file under a separate root: `schema_version`
   and `tasks`, each with `id`, `family`, `prompt`, `skill_ids`, `license` and an
   existing CodeJudge `problem` contract. Expected outputs stay outside run
   artifacts and candidate containers. Families and normalized answer duplicates
   are checked across training/validation, and evaluation families must be disjoint.
4. Create the immutable experiment manifest. Preflight rechecks hashes, licenses,
   separation, dependencies, actual device visibility, storage and isolated judge.
   A scaffold can inspect its unavailable baseline and manual proposal; it cannot
   train. Real modes stop before baseline if a prerequisite is unavailable.
5. Evaluate the unchanged student under deterministic greedy decoding with at
   most 512 new tokens per task (128 for the fixture). Model outputs receive no execution assistance.
   Both branches use the same prompts, task order, decoding and judge limits.
   Treat these tasks as a held-out development comparison. A separate
   one-shot sealed final test exists (`lab final-evaluate`); it never feeds back.
   Do not call the results a final generalization benchmark.
6. Review the exact proposal, evidence references and uncertainty. Approval binds
   `plan_id` and canonical SHA-256 `plan_hash`. Manual edits can lower optimizer
   steps, learning rate or adapter rank within the created envelope; immutable
   identity, data, device, sequence policy and budget cannot change. Editing
   invalidates the previous hash. Expanded scope requires a new run.
7. Train using only the approved snapshot. PEFT performs answer-masked causal
   supervised optimization, logs real training and development validation loss,
   checks nonzero adapter parameter change and saves safetensors. Seeds and
   installed versions are recorded; perfect GPU determinism is not claimed.
   Every completed step saves a safe checkpoint. Pause waits between steps;
   resume retains the live optimizer. Stop/cancellation retains the last written
   checkpoint. There is no optimizer continuation after process exit/restart.
8. Load the candidate in a clean worker process, verify base immutability and run
   the same isolated evaluation. CodeJudge infrastructure failures produce null
   outcomes, not student failures. Static findings never substitute for passing
   tests. Python is the supported isolated language; C++ isolation is unavailable.
9. Compare paired task outcomes, correctness counts and denominators, report
   regressions and expose the verified textual diff. `fixed_control` stays
   `not_run` until `student-control.json` is run as its own matched experiment;
   retention tasks are pending.
   Runtime measurements are per-task observed wall time including container startup; peak candidate memory
   is unsupported and must remain null. A lower loss does not imply coding gains.
10. Export manifests, plan, approval records, event history, metrics, evidence and
    limitations. Explicit promotion registers an adapter separately and checks
    its fingerprint. It never merges with or replaces the original base.

The default envelope is one intervention, eight optimizer steps, eight total
generated samples across both branches, 8,192 training tokens, 300 seconds, 256
MiB artifacts and 6 GiB allocator allowance. JSON can lower or raise these only
within hard validation bounds. Durations include approval/pause waiting once
work resumes. No background overnight approval or unbounded retry exists.
Disk and duration limits are checked periodically; they are not filesystem
quotas. CUDA limits apply to the allocator, not total GPU reservation. CPU
trainer resident memory is sampled and an over-budget worker is terminated;
this is not a hard OS quota. Use an appropriately
constrained trusted worker environment when a hard host memory cap is required.

The `fixture` backend is an owned rank-factorized character softmax model with
real gradient updates and JSON adapter reload. It is a synthetic optimizer and
protocol fixture, not a pretrained coding model. Its measurements cannot support
claims about transformer learning, GPU throughput or coding improvement. Its
complete experiment still requires independent isolated evaluation; the
`fixture-smoke` command explicitly tests training/reload only.

Secret scanning is heuristic and cannot certify data privacy. Licenses require
human review; family labels require independent curation. Known protected data,
unknown licenses, duplicates and unresolved verification are rejected. GitHub reads
need an exact owner-approved scope, and controller fine tuning needs its own approval
and explicit start. No publishing, host execution of generated code or NNM is enabled.
