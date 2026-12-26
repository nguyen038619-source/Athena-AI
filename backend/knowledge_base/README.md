# ATHENA statistical knowledge engines

Working CPU-only Impression and Skill Gap engines, an append-only SQLite evidence
ledger, assessment proposals and reproducible synthetic comparisons. Python 3.11+
and its standard library are sufficient; tested on Python 3.15.2/macOS arm64.
No installation, neural model, network connection or GPU is required.

## Run from the ATHENA root

```sh
PYTHONPATH=backend/knowledge_base python3 -m athena_knowledge engines
PYTHONPATH=backend/knowledge_base python3 -m athena_knowledge demo --output /tmp/athena-learning-demo
PYTHONPATH=backend/knowledge_base python3 -m athena_knowledge --state /tmp/athena-learning-demo/ledger.sqlite3 profile --scope /tmp/athena-learning-demo/scope.json --targets /tmp/athena-learning-demo/targets.json
PYTHONPATH=backend/knowledge_base python3 -m athena_knowledge --state /tmp/athena-learning-demo/ledger.sqlite3 replay
PYTHONPATH=backend/knowledge_base python3 -m athena_knowledge --state /tmp/athena-learning-demo/ledger.sqlite3 export --kind scientific
python3 backend/knowledge_base/scripts/check.py
```

Demo and simulation output directories must be new. Choose another path for each
run; existing history is never overwritten. The demo runs 15 synthetic observations,
commits each forecast before its outcome, updates both engines, produces capability
profiles, proposes an informative assessment and verifies replay. Its SQLite file
and `demo.json` are actual generated state; outcomes are explicitly synthetic.

## API and evidence

Set `PYTHONPATH=backend/knowledge_base` for imports. Public entry points include
`ImpressionEngine`, `SkillGapEngine`, `KnowledgeRuntime`, `Evidence`, `Scope`,
`Task`, `Taxonomy` and `Configuration` from `athena_knowledge`.
Register taxonomy/task mappings before `predict` and `ingest`; forecast attempts
must have unique IDs and scope. Use `Evidence.from_dict` on external metadata.
Missing verification/approval defaults abstain. Direct engines support pure
prediction and checked observations; the runtime supplies durable commitments.

Five versioned [schemas](schemas/) describe actual emitted evidence, expectations,
impressions, profiles and proposals. The CLI also exposes `validate`,
`taxonomy-register`, `task-register`, `predict`, `ingest`, `impression`, `state`,
`history`, `propose`, `intervention-record` and `export`; use `--help` for each.
`--state` precedes the subcommand. JSON is written to stdout, diagnostics to stderr.
Exit codes: 0 success; 2 invalid input; 3 persistence/I/O; 4 unavailable/cancelled;
5 numerical failure; 6 budget violation. An unassessed profile is a valid result.

## Reproduce comparisons

```sh
PYTHONPATH=backend/knowledge_base python3 -m athena_knowledge simulate --manifest backend/knowledge_base/experiments/protocol-v1.json --output /tmp/athena-learning-comparison --budget-seconds 180
python3 backend/knowledge_base/scripts/measure_scaling.py /tmp/athena-learning-scaling.json
```

The frozen protocol runs 540 bounded runs across ten held-out seeds. Raw records,
manifest, summaries and scientific source hashes are in
[experiments/results-v1](experiments/results-v1/). SIGINT stops between runs while
retaining completed records; the time budget is checked between bounded runs.
The scaling script takes one new output-file path. No dependency downloads
are needed; [dependencies.lock.json](dependencies.lock.json) records this.

## Interpreting results

The exact Beta reference applies to clean exchangeable binary tasks. The finite
grid candidate accounts for declared difficulty and fair-bit contamination;
incorrect anchors can make it worse. Neither is a general model of intelligence.
Information gain is a proposal score in nats per cost unit, not neural learning.
Targets, minimum counts, priors and decision thresholds are provisional.

Read [implementation status](IMPLEMENTATION_STATUS.md),
[experiment results](../../docs/research/EXPERIMENT_RESULTS.md),
[limitations](../../docs/research/LIMITATIONS_AND_FAILURE_CASES.md) and
[PC handover](../../docs/integration/PC_MODEL_TRAINING_HANDOVER.md).
The native CLI, gateway and UI do not call these engines yet.
