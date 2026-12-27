# Training Lab demo runbook

Run from the repository root. These commands are implemented; the verification
record distinguishes completed CPU/scaffold checks from untested GPU execution.

```sh
cmake --build build -j 4
python3 -m unittest discover -s training_lab/tests -v
python3 training_lab/tests/gateway_integration.py build --desktop
```

Prepare and verify a synthetic CPU adapter independently of CodeJudge. On this
development host `.athena/lab-workspace` and its smoke output already exist; skip
these two commands or use a fresh workspace path for another run:

```sh
python3 -m training_lab init-fixture --workspace .athena/lab-workspace
python3 -m training_lab fixture-smoke --workspace .athena/lab-workspace
```

Outputs include `smoke/adapter/adapter.json`, `smoke/checkpoint_manifest.json`,
`smoke/last_good.json`, `smoke/checkpoints/step_000008/adapter.json` and
`smoke/result.json`. Existing setup/smoke outputs are refused rather than
overwritten. This is labeled SYNTHETIC FIXTURE and does not run code evaluation.

Start both services with the existing KeyForge state and authenticate the native
client using the project's existing credential workflow:

```sh
python3 -m training_lab launch --workspace .athena/lab-workspace --gateway build/athena-gateway --gateway-state .athena
```

In another terminal:

```sh
build/athena lab status --json
build/athena lab register --config .athena/lab-workspace/register.json --json
build/athena lab create --config .athena/lab-workspace/scaffold.json --json
build/athena lab list --json
```

Use the returned ID in the implemented commands below:

```text
build/athena lab start RUN_ID --json
build/athena lab inspect RUN_ID --json
build/athena lab events RUN_ID --after 0 --json
build/athena lab report RUN_ID --json
build/athena lab cancel RUN_ID --json
```

Open the existing native desktop and select **Training Lab**. Open the run ID.
The scaffold progresses through preflight, an explicitly unavailable baseline,
and a reviewable manual plan. It records actual events and missing capabilities.
Training approval is disabled in the scaffold and rejected by the backend.
No progress graph or comparison is synthesized. Run `events` again with the
returned cursor to reconnect without duplicate events; desktop polling does this
automatically and retains at most 80 visible events.

For actual model training, complete [PC setup](TRAINING_LAB_PC_SETUP.md), register
the approved local safetensors student, provide independently verified licensed
training records and an isolated judge, then create a new `local_peft` config.
Use `fixture-run.json` only for a synthetic full-pipeline test with isolation.
Preflight must pass. Read the exact plan and its hash before:

```text
build/athena lab approve RUN_ID --plan-id PLAN_ID --plan-hash PLAN_HASH --json
build/athena lab pause RUN_ID --json
build/athena lab resume RUN_ID --json
build/athena lab evidence RUN_ID --json
build/athena lab comparison RUN_ID --json
build/athena lab report RUN_ID --json
build/athena lab promote RUN_ID --json
```

`promote` is an explicit operator action with a separate permission. In the UI,
type `PROMOTE` before using its promotion control. Students are never promoted
automatically. `pc-train` may select a tuned controller that scored at least as well as
its base; the owner approves that in advance by typing `TRAIN`.

The artifact workspace is `state/runs/RUN_ID`: immutable `manifest.json`,
`plan.json`, dataset snapshots, branch results/metrics, candidate adapter and
checkpoint metadata, comparison JSON/plots/report, exported events/approvals,
`report.json` and private trusted job files. Protected expected outputs remain
outside that directory. Report export returns actual state even after failure.

Previously completed runs can be opened by ID, with their original timestamps
and COMPLETE status. This version has no replay animation and no claim that
opening recorded artifacts starts a new live experiment. The CLI remains usable
without the desktop. There is a cursor polling command, not an implemented
`watch` command.


For the revised two-branch scaffold demo, a fresh fixture setup also generates
`data/owned-research.json` and `research-run.json`. Register the fixture base,
create a run from `research-run.json`, start it and inspect:

```text
build/athena lab research RUN_ID --json
build/athena lab feedback RUN_ID --json
```

The scaffold genuinely schedules independent-first callbacks and validates the
owned source snapshot. Its proposals are explicitly operator-provided fixtures;
there is no live GitHub crawl, model independence claim, completed strategy
comparison or student benchmark. A real controller, approved data and verified
runner remain required for an empirical model experiment. Development forecast
and outcome records live in a dedicated lab-owned ledger; the externally
configured read-only knowledge ledger is not modified.
