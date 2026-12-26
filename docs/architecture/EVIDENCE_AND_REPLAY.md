# Evidence and replay contract

Implementation: `backend/knowledge_base/athena_knowledge/{contracts,evidence,runtime}.py`.
Contracts and schemas are version 1.0.0. Evidence carries a stable ID, attempt,
scope, task mapping/version, provenance, observed/received UTC times, verification,
split, eligibility, license, content hash, parents and optional correction link.
External records must pass `Evidence.from_dict`; absent approval/verification
does not become trusted by default. No problem solutions or secrets belong here.

## Ordering and atomic state

SQLite sequence order is authoritative ingestion order; timestamps constrain
forecast validity but never reorder history. Each accepted event, its derived
impressions and its knowledge snapshot commit in one `BEGIN IMMEDIATE`
transaction. A failure rolls the whole transaction back. Same ID/same payload is
idempotent; conflicting duplicates fail. SQL triggers reject event/snapshot
updates and deletes. Typed ingest rejections record a reason and payload hash
separately without applying evidence; invalid raw JSON rejected before construction
is reported by the CLI and is not persisted as a payload.

Corrections append a new ID with `supersedes`; scope, attempt and task must agree.
The original remains auditable and becomes inactive. References to absent parents,
incompatible corrections and repeated correction branches fail. Dependency bridges
and corrections recompute eligibility and state rather than subtracting a guessed
fraction from an old posterior. Latest impressions are versioned by ledger revision.

Within each scope/skill, connected task, dependence-group, content-hash and parent
relationships form conservative components. Only the earliest eligible active
observation contributes once. Raw attempts and effective observations are separate.
Ten test cases in one CodeJudge report are one task response. New information that
joins two previously separate components can reduce historical effective counts.

## Forecast commitments

`predict` registers one immutable forecast per scope/task/attempt, with the actual
policy prior reference, task context and creation time. It must precede both the
observation timestamp and evidence ledger sequence to receive prequential scores.
It cannot target an already observed attempt. Missing/late/mismatched forecasts
have null scores and reasons, although independently eligible evidence may still
update the declared prior. Synthetic clocks are permitted only in synthetic scopes.

During correction replay the historical forecast is preserved: its probability
is not recomputed using future knowledge. `forecast_prior_id` identifies the
original forecast state while `prior_id` identifies the reconstructed update
state; a difference flag exposes revision-induced differences. Forecast scores
and realized posterior KL therefore remain distinct quantities.

## Isolation and protected evidence

Model, checkpoint, agent, protocol, reference distribution, metric, mode, hardware
and anchor define a scope. Estimates never silently merge scopes. Taxonomy and
task registrations are hashed into snapshot state. Configuration is immutable for
a ledger; changed priors or policies require a new explicitly configured ledger.

Held-out/protected records, invalid evidence and their descendants/hash aliases
do not drive adaptive estimates, proposals or training-candidate exports. Later
taint discovery causes replay. Default impression queries redact tainted records;
explicit audit access retains lineage. Export requires eligible, permitted source
metadata and eligible ancestry, and emits review candidates only.

## Recovery

Restart verifies canonical event hashes and loads a checked snapshot. `replay`
rebuilds both separate engines from the authoritative ledger and reports whether
the persisted snapshot matches; it does not silently overwrite history. Forecast
commitments, proposals and synthetic intervention records are ledger events but
do not independently update student skill. Direct engine APIs have in-memory
dedup/replay guards; durable transactions and trusted forecast timing require
`KnowledgeRuntime`. See [limitations](../research/LIMITATIONS_AND_FAILURE_CASES.md).
