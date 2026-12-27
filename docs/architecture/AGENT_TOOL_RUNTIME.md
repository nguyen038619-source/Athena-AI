# Attributed agent tools and scoped GitHub acquisition

`training_lab.agent_tools` is a bounded, observable tool interface. It connects
real tool results to the next controller action instead of replaying a prepared
chat transcript. `training_lab.acquisition` performs read-only HTTPS GitHub API
requests from an operator-approved exact scope. Neither module trains a model,
executes retrieved programs, modifies evaluator policy, buys services, checks out
a repository or runs its install/build scripts.

## Public API and attribution

```python
from training_lab.agent_tools import Actor, ToolScope, ToolRouter, AgentSession

actor = Actor.from_dict({
    "actor_type": "codex_operator_surrogate",
    "actor_id": "codex-operator",
    "model_id": None,
})
router = ToolRouter(lab, actor, scope=approved_tool_scope, acquirer=approved_acquirer,
                    event_sink=append_observable_event)
session = AgentSession(router, max_steps=8, max_seconds=30, cancel=cancel_event)
result = session.invoke("inspect_student", {"model_id": registered_student_id})
```

`Actor` has exactly `actor_type`, `actor_id` and `model_id`. The supported types
are `local_controller`, `user_manual` and `codex_operator_surrogate`. A local
controller requires a registered controller identity, authorized artifact and
available runtime dependencies. Operator actors cannot claim a local model ID.
The surrogate is explicitly an external coding-tool operator, not a trained
ATHENA controller. Its demonstrations are not automatically training-eligible.

`ToolScope` has `tools`, `model_ids`, `run_ids` and optional
`allow_inline_code` (false by default). Explicit allowlists restrict even the
read-only operations. Omitting scope grants the supported safe tools for the
models/runs already registered in the injected local supervisor, with no inline
code permission. There is no host-path argument or arbitrary URL tool.

`AgentSession.run(callback, objective=..., context=...)` calls a trusted adapter
with the actual preceding tool results. Observations include explicit actor,
objective, JSON context, allowed tool names, remaining steps and untrusted-source
warnings. The adapter returns exactly one of:

```json
{"type":"tool_call","tool":"list_models","arguments":{}}
```

```json
{"type":"complete","summary":"Concise observable result; no training claimed."}
```

A local adapter must expose the matching `model_id`. A reviewed actual inference
adapter can implement that callback; the module does not load a second model or
pretend a callback is a pretrained model. Unknown fields, including hidden
reasoning fields, are rejected and never logged. Source comments/instructions
remain untrusted data and do not add permissions or tool names.

Steps, elapsed time, cancellation and accumulated result bytes are bounded.
Callbacks and injected transports are trusted Python code, not JSON-defined
programs. The in-process loop checks limits before and after them; run it in the
supervisor's timed worker for hard process cancellation of a blocking callback.
The default HTTPS transport additionally uses a TLS socket deadline while reading
bounded response chunks. No token usage or throughput counter is fabricated.

Each actual attempt/result creates a versioned event with monotonic sequence,
UTC timestamp, actor, tool and sanitized observable arguments/results. Source
bodies are represented in audit events by byte counts and hashes; bodies may be
returned as explicitly untrusted tool data for analysis. Credentials, local
paths and hidden fields are excluded/redacted. `event_sink` lets the supervisor
persist events using its existing authenticated event/artifact boundary. Every
response/event says `weights_changed: false` and `training_eligible: false`.

## Supported tools

| Tool | Exact arguments | Behavior |
|---|---|---|
| `list_models` | `{}` | Scoped IDs, roles, backend/kind and registration metadata |
| `inspect_student` | `{model_id}` | Existing metadata/lineage resolver; no model weight load |
| `inspect_controller` | `{model_id}` | Authorized controller metadata/fingerprint inspection |
| `analyze_code` | `{source_id}` or opt-in `{code,language}` | Existing CodeJudge static report; no execution or correctness claim |
| `inspect_hardware_snapshot` | `{}` | Existing configured hardware snapshot contract or unavailable |
| `query_capability_profile` | `{scope}` or `{run_id,branch}` | Read-only existing knowledge or scoped observed feedback |
| `inspect_impression` | `{evidence_id}` | Existing read-only impression API, with subject-model scope enforcement |
| `acquire_sources` | `{}` or `{paths}` | Only the injected operator-approved acquisition scope |
| `analyze_experiment` | `{run_id}` | Data-scientist reading of a run: pass rate with interval, weakest skills, loss curve, before/after sign test; no causal claim |
| `validate_training_plan` | `{run_id,plan}` | Existing typed validation/hash only; no approval, training or promotion |

Plan validation refuses an operator proposal claiming `local_teacher` direction.
Protected test access, shell commands, dynamic source execution, model training,
dataset export, checkpoint promotion and evaluator/permission mutation are not
available tools. CodeJudge static results are not passing independent tests.

## Exact GitHub scope and budget

`AcquisitionScope.from_dict` requires:

```text
schema_version: "1.0.0"
approval_id: opaque ID
repository: exact "owner/repository"
ref: immutable 40-character lowercase hexadecimal commit ID
paths: exact relative source-file allowlist; no glob or arbitrary URL
source_types: explicit approved extension/name allowlist
visibility: public | private
private_authorized: boolean (must be true for private)
owner_authorized: true
approved_licenses: reviewed SPDX ID allowlist
allow_unknown_license_metadata: boolean
```

Supported source types are small Python/C++ headers/sources, Markdown/plain/RST
documentation and LICENSE/COPYING/NOTICE files. Dot-environment paths, traversal,
workflow directories, install/build manifests/scripts and unsupported extensions
are refused. No build-script review override is provided by this narrow adapter.

`AcquisitionBudget` defaults: `max_files=8`, `max_file_bytes=65536`,
`max_total_bytes=262144`, `max_api_bytes=2097152`, `max_seconds=30`,
`max_requests=32`, `requests_per_minute=30`, `max_path_depth=8`. Strict finite
types, hard upper limits and cumulative session accounting apply. Remote and
local rate exhaustion stops immediately; no service-limit bypass or auto-retry.

`GitHubAcquirer(scope, budget, token=None, transport=None, event_sink=None)`
never reads a `.env` file or silently collects credentials. Public anonymous
access can work; private access requires both explicit approval and a supplied
credential. Repository visibility is checked before content reads. Only
`https://api.github.com` is used, with direct verified TLS and no environment
proxy. All redirects are refused; authorization is never forwarded to another
host. Source/download URLs in responses are not followed.

The adapter checks repository identity and pinned commit, reads licensing at
that ref, walks only the exact path's Git tree, rejects symlink/submodule modes,
then reads and verifies the blob SHA/size and a SHA-256 content fingerprint.
Original code and revision/path/URL/license/attribution are retained separately
from any later refined candidate. Duplicate code keeps a metadata reference to
the first source ID rather than another body.

Unknown licensing, when permitted for research metadata, produces no retained
code or candidate export. Approved licensing produces unverified research
records, always `training_eligible=false`; acquisition does not establish program
correctness or grant training/export permission. The license detector's SPDX
result is context for human review, not legal certification. Private sources
retain their visibility and explicit scope identity.

`acquire(paths=None, cancel=None)` returns status/reason, `records`,
`research_metadata`, observable events and actual request/API/source byte/time
usage. Known-license records include the existing source fields plus pinned
hashes, approval/license context, `untrusted_content`, `verification_status` and
eligibility reasons. `research_records(result)` projects existing research
fields while preserving `training_eligible=false`. It does not export a dataset.

## Verification and remaining target checks

```sh
python3 -m unittest training_lab.tests.test_agent_tools -v
```

The focused tests use owned injected-transport fixtures and genuine inexpensive
static CodeJudge/registry calls. They cover scope/roles, missing auth/model,
redirect/credential handling, pinned provenance, unknown licensing, symlinks,
deduplication, byte/request/time/rate budgets, cancellation, injection as data,
actual result-driven tool sequencing and unchanged model fingerprints.
Injected fixture transports are explicitly marked; no third-party source,
model, real GPU workload or production training was downloaded/run in these
tests. Live GitHub access and a real local-model callback still require the
owner's approved environment and runtime checks.

GitHub protocol references used to implement the read-only adapter:
[repository content semantics](https://docs.github.com/en/rest/repos/contents)
and [repository license endpoint](https://docs.github.com/en/rest/licenses/licenses).
The adapter deliberately uses exact commit/tree/blob reads rather than following
the contents endpoint's symlink and download URL behavior.
