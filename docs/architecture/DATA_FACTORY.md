# Role-separated data factory

`training_lab.datasets` prepares data; it does not download a model or dataset,
train either production role, scrape provider outputs, or modify statistical
Impression/Skill Gap mathematics. The owned corpus comes from deterministic
Python definitions in `dataset_fixtures.py`, source revision
`athena-owned-data-factory-v2`. Its declared source license is owner-held
(`owned`); review distribution licensing before public release.

## Stable integration API

```python
from training_lab.datasets import (
    prepare_demo, validate_dataset, dataset_manifest, export_dataset,
    validate_export, tokenizer_qa, validate_controller_target)

manifest = prepare_demo(data_root, protected_root)  # Nonoverlapping roots.
qa = validate_dataset(data_root / "controller/source.json", role="controller")
export_qa = validate_export(data_root / "controller/export.json", role="controller")
```

`prepare_demo(data_root, protected_root, *, runner=None, tokenizer=None,
sequence_length=2048)` returns actual source counts, split/skill counts,
canonical SHA-256 hashes, QA outcomes, protected counts/hashes and export paths.
Identical output is idempotent; changed existing artifacts are refused rather
than overwritten. Use a fresh versioned destination when adding independently
verified results or changing a tokenizer QA configuration.

`validate_dataset(dataset_or_path, *, role=None, protected=None, tokenizer=None,
sequence_length=2048)` validates rich version-2 source records. `protected` is an
optional version-2 protected-record object/file used for cross-split QA.
`dataset_manifest(dataset_or_path)` validates and reports exact counts/hashes.
`export_dataset(dataset_or_path, destination, *, role, protected=None,
tokenizer=None, sequence_length=2048)` writes version-1 runtime-compatible JSON
and `<destination>.manifest.json`. `validate_export(path, *, role,
tokenizer=None, sequence_length=2048)` rechecks role, hash, verification,
eligibility, source reports, split counts, duplicate checks and tokenization.

## Prepared output and exact default counts

| Role | Source train | Source development | Diagnostic negatives | Protected | Eligible SFT rows without a runner |
|---|---:|---:|---:|---:|---:|
| Controller | 40 | 10 | 0 | 10 | 50 |
| Student | 6 | 3 | 2 | 3 | 0 |

The 60 controller exercises span ten topics: fit diagnosis, informative
diagnostics, targeted curriculum, comparable measurements, adapter
compatibility, resource planning, data/evaluator distinction, retention,
proposal validation and outcome iteration. Each topic has six distinct declared
case families: four train, one development and one protected. All metrics in
these scenarios are **hypothetical inputs**, not measurements of ATHENA or any
student. Targets are authored structured decisions, independently rechecked by
deterministic evidence, action, schema, resource and scenario rules. Correct
rejection/request-for-evidence decisions are positive teaching examples.

The student corpus includes 76 project-written reference candidates (AI-assisted; 64 train, 12 development) and two
intentionally wrong diagnostic attempts. No reference becomes a positive target
merely because it was written by an agent. With no verified runner, student SFT
export is explicitly blocked. A supplied runner must already advertise all
required CodeJudge isolation guarantees; the factory then calls actual CodeJudge
analysis/judging and accepts only matching source hashes and all-accepted tests.
The adapter never falls back to host execution. Real runner execution was not
available on this development host; unit acceptance reports are labeled protocol
fixtures and do not establish execution correctness.

Files under `data_root`:

- `manifest.json` with actual counts, source/QA hashes and honest limitations.
- `controller/source.json`, `controller/export.json` and its manifest sidecar.
- `student/source.json`; student `export.json` and `reports/` only when eligible
  train and development examples have independent acceptance evidence.

Files exclusively under `protected_root`:

- `controller_records.json`, `student_records.json` for protected-family QA.
- `controller_diagnostics.json` with role, protected-diagnostic split, ten
  decision tasks and six held-out planning tasks; target decisions are withheld from generation prompts by the evaluator.
- `student_diagnostics.json` with three independent CodeJudge problem contracts.

Protected source roots cannot overlap writable training roots. Protected examples
never enter SFT records; export sidecars retain only exclusion family/hash
metadata. Negative and unavailable student attempts stay diagnostic-only.

## Runtime format and masking

An export has `schema_version: "1.0.0"`, `role: "student" | "controller"` and
`records`. Each record has the existing runtime's `id`, `family`, `split`
(`train`/`validation`), `prompt`, `answer`, `license`, `source_revision`,
`verified: true`, `training_eligible: true` and `skill_ids`. Student records also
point to a relative `verification_report`; its report must match sidecar evidence.
Controller answers are canonical JSON with decision, action, evidence IDs,
bounded budget, compatible hyperparameters, concise rationale and an explicitly
unknown/hypothetical expected outcome. The sidecar preserves verification and
provenance; it contains no protected diagnostic contents.

The supplied tokenizer must implement the HF callable interface
`tokenizer(text, add_special_tokens=bool)["input_ids"]` returning integer IDs.
QA matches the existing trainer's exact `prompt + "\n" + answer` format: prefix
tokens have labels `-100`, answer labels are unmasked, and any truncation blocks
export readiness for that chosen sequence budget. A tokenizer chat template is
reported as unused, not silently applied to a trainer that uses raw format.
No tokenizer means **unavailable** compatibility, not a guessed pass. An explicit
test-only tokenizer should set `is_test_fixture=True`; QA then reports synthetic
scope and never claims production tokenizer compatibility. A supplied real
tokenizer with an identity must still be matched to the registered checkpoint
by the training preflight; this module does not download or identify weights.

QA rejects unknown fields, roles/licenses, unreviewed sources, possible secrets,
nonfinite values, invalid target plans, inconsistent fingerprints, family
contamination, normalized prompt/solution duplicates, near text duplicates and
identifier-renamed Python solutions crossing splits. Checks are conservative
heuristics, not a proof of semantic independence or universal correctness.

Verified CPU check: `python3 -m unittest training_lab.tests.test_datasets -q`.
The corpus is deliberately small and synthetic. It is pre-training infrastructure,
not evidence of an improved model, real diagnostic performance or generalization.
