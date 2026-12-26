# CodeJudge hardware bridge

CodeJudge remains usable independently. Its default analysis does not discover
hardware, sample counters, allocate benchmark buffers or import this optional
package. The native library also works without CodeJudge or ATHENA.

## API

The C++ header and Python shim define HardwareSnapshotProvider, TelemetryProvider,
CharacterizationProvider and ResourceGraphQuery. Python CodeJudgeHardwareContext
holds a frozen HardwareSnapshot plus optional separately collected Measurements.
The JSON-schema/semantic validators check provenance, topology and native-compatible
fingerprints before attaching anything. Known measurement contexts must match
inventory_hash (or the exact fixture snapshot reference) and synthetic status.
Synthetic values cannot be promoted to measured observations.

```python
from hardware_palace import HardwareSnapshot, CodeJudgeHardwareContext, attach_to_report

snapshot = HardwareSnapshot.from_path('/private/tmp/dev-hardware.json')
context = CodeJudgeHardwareContext(snapshot)
report_with_context = attach_to_report(existing_report, context)
```

NativeProvider requires an explicit absolute path to the standalone collector
executable and uses fixed argument arrays with a credential-free environment.
snapshot(), sample() and characterize() are separate explicit calls. Nothing
starts during provider construction. The native collector does not execute
candidate code or bypass CodeJudge's existing isolation refusal.

CLI integration:

```sh
PYTHONPATH=CodeJudge/src:hardware_palace/python python3 -m codejudge analyze CodeJudge/examples/linear.py --hardware-snapshot /private/tmp/dev-hardware.json --format json
```

Measurements may be included with --hardware-telemetry and
--hardware-characterization; both require --hardware-snapshot. Without the
optional shim on Python's import path, the requested bridge returns exit 4 with
HARDWARE_BRIDGE_UNAVAILABLE. Without these flags there is no new dependency.

## Report compatibility

CodeJudge's existing schema 1.0.0 supports string environment pairs. The bridge
adds hardware_snapshot_id, hardware_inventory_hash and a versioned JSON-encoded
hardware_context there, plus an explanatory limitation. A separate context schema
describes the structured value. This preserves compatibility without changing
the existing findings, complexity claims, performance metrics, test results or
correctness/resource verdicts. The bridge never merges collector RSS/CPU counters
into candidate performance measurements.

Queries answer only explicit graph relationships: cache sharers, accessible
allocation pools and their visible capacities, reported backends and collector
environment limits. Unknown membership returns unknown, not a guessed set of
cores. Hardware backends may be collector-visible while inaccessible to a judge;
judge_environment therefore remains null with an explicit reason until independently
measured in a future isolated runner.

Resource categories expose possible allocation/cache/transfer pressure and
compute-versus-memory uncertainty with assumptions and evidence. Static repeated
allocation findings can create an advisory hypothesis; they do not establish a
bottleneck. Missing working-set/reuse/transfer evidence remains insufficient.
No CPU cache miss is inferred from a system counter. No hardware value changes
Big-O, selects unsafe flags, rewrites source or ranks code with a universal score.

Optional roofline comparison is deferred. The implemented warm-working-set
throughput and LCG source-operation measurements are deliberately not presented
as DRAM bandwidth, peak FLOPS or a program runtime prediction.
