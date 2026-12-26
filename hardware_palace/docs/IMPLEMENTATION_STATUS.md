# Hardware memory palace — Phase 1 handover

## Implemented

Independent top-level hardware_palace/ package, native C++20 library, standalone
athena-hardware executable and athena hardware subcommands. Discovery, graph
construction, validation/query, telemetry, characterization, visualization and
the optional Python CodeJudge bridge are separate modules. No existing native
frontend/controller/assets or research implementation was changed.

The graph covers all 13 resource kinds and seven relations, with typed units,
null/reason availability, per-field provenance, timestamps, sorted serialization,
containment/reference/unit validation and portable static inventory fingerprints.
Immutable C++/Python references, shared cache deduplication, unified-memory
semantics, guest/collector scope and explicit environment-limit queries are tested.

macOS collection uses supported system APIs and allowlisted keys. It reports
architecture, global CPU brand/features, separate core/logical counts, reported
socket/cache descriptors, visible RAM, Metal device/shared-memory capabilities,
logical root filesystem capacity and exposed execution limits. Unexposed core,
cache, NUMA and interconnect relationships remain unknown. No serial, username,
MAC address, hostname, credentials or storage file contents are queried.

Explicit sampling collects CPU tick utilization, collector RSS and an available
memory estimate, with unavailable GPU/temperature/live-frequency metrics. Explicit
microbenchmarks provide bounded warm-working-set sequential read throughput,
dependent-load latency and unsigned LCG source-operation throughput. Reports
retain raw trials, compiler/flags/backend/size/seed, median and MAD. They do not
claim DRAM peaks, FLOPS, bottlenecks or arbitrary runtime predictions.

JSON, DOT, standalone SVG and offline zoom/scroll HTML exports work without
Graphviz or external web resources. Shared resources appear once, unknown fields
are visible on nodes and inventory/telemetry layers remain separate. A read-only
view adapter is available for future UI use; RmlUi was not redesigned.

CodeJudge accepts opt-in --hardware-snapshot/--hardware-telemetry/
--hardware-characterization. The bridge validates fingerprints and scopes,
preserves correctness/Big-O/resource verdicts and distinguishes collector-visible
capabilities from the unmeasured isolated judge environment. Resource hypotheses
are advisory or explicitly lack evidence. No automatic source/flag selection occurs.

## Partial or unsupported

| Area | Actual limitation |
|---|---|
| Linux / Windows discovery | Stub adapters with explicit unavailable values; real sysfs/procfs/cgroup and Windows topology/DXGI adapters remain to be implemented before a PC scan is meaningful on those OSes. |
| macOS physical topology | Count-derived core/logical ordinals and cache-size descriptors; no invented sibling/cache-instance/NUMA/socket wiring. Global CPU model is not per-socket identity. |
| GPU inventory | Collector-visible Metal devices; unified/system allocation paths. Dedicated VRAM total and physical PCIe wiring/link negotiation are unavailable. |
| GPU/thermal/frequency counters | Explicitly unavailable. No NVML/vendor SDK is installed or dynamically loaded. |
| Characterization | CPU/working-buffer loops only. GPU transfers/compute and theoretical roofline are deferred. Buffer cap is not a total-process RSS limit; elapsed deadline is soft between bounded blocks/setup. |
| Storage | Logical root filesystem capacity/type only; no physical device/media enumeration. |
| Execution environment | Exposed positive VM flag and RLIMIT_AS scope; effective affinity/quotas/physical memory limits can remain unknown. No claim of verified bare metal. |
| UI / editors | Read-only export/adapter, no embedded RmlUi hardware page. Neovim/VS Code behavior from CodeJudge was not changed by this phase. |
| Other architectures/platforms | Built and run on arm64 macOS only. Generic C++ paths and synthetic fixtures do not establish Linux/Windows production compatibility. |

## Commands tested

From the ATHENA root:

```sh
python3 hardware_palace/scripts/check.py
python3 hardware_palace/scripts/check.py --standalone --build-dir /private/tmp/hardware-palace-standalone
ctest --test-dir build --output-on-failure
```

Observed: **96 native checks passed; 21 hardware Python integration tests passed**.
The full root CTest suite passed **7/7 entries**, covering the five existing
infrastructure/CLI tests plus the two hardware suites. The final full run had
read-only OS and loopback access, so the hardware sysctl reference comparison
ran rather than skipping. Earlier sandboxed runs explicitly skipped that one
reference-tool comparison when macOS denied the sysctl executable.

Standalone configuration/build and both standalone CTest entries passed. Its
integration suite skips the ATHENA-command test because no integrated CLI path
is supplied; this confirms the package can build/run without linking ATHENA.
The available CodeJudge API/CLI bridge checks still run in this checkout.

CodeJudge regression command, from CodeJudge/:

```sh
python3 -m unittest discover -s tests -q
```

All **73 existing CodeJudge tests passed** after adding the optional CLI flags.
No timing values are used as fixed acceptance thresholds. Characterization
tests use a 64 KiB working-buffer cap and a short budget; cancellation and
unavailable/synthetic counters are tested. No generated candidate code is run.

Examples exercised include scan, all seven fixtures, cache/memory/backend/limit
queries, saved-snapshot compare/inspect, DOT/SVG/HTML/view adapter, telemetry,
bounded characterization and context attachment with unchanged CodeJudge verdicts.
The synthetic example snapshots in fixtures/ are validated, not actual hardware
measurements. Actual scans/views are stored outside the repository.

## Dependencies and build notes

Verified toolchain: CMake 4.4.4, Apple Clang 21.0.0, OpenSSL 3.6.4, Python 3.15.2.
Minimum declarations: CMake 3.24, C++20, Python 3.11 for the optional shim/tests.
Existing nlohmann/json 3.12.0 and CLI11 2.5.0 dependencies are reused; no downloads,
paid APIs or privileged installation were performed. Standalone CLI11 headers
emit a libc++ deprecation warning about wstring_convert, without failing the build.
No third-party source or existing project license was changed. Frameworks are
the system Foundation/Metal SDK; SHA-256 uses OpenSSL's established API.

## Migration and phase boundary

Read [PLATFORM_SUPPORT.md](PLATFORM_SUPPORT.md) before moving to the target PC.
Its hardware is not assumed to match this Mac. Implement and verify its OS
adapter, re-scan, check limits and re-characterize explicitly there. Do not reuse
the Mac's constants as PC measurements or equate collector capability with runner
access. Phase 2, model training, weights, Impression and Skill Gap remain untouched.

The supplied implementation prompt was read directly from Downloads and was
never copied into ATHENA. CLAUDE.md remains the user's requested reference content
plus their prompt-file cleanup rule; no additional instructions were inserted.
