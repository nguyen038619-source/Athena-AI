# Hardware memory palace

An independent native C++20 package for deterministic, inspectable hardware
inventory. It builds a typed resource multigraph, keeps live counters separate,
and offers explicitly invoked bounded characterization. It does not train models,
change hardware settings, infer physical wiring or predict arbitrary program speed.

The current native discovery adapter is macOS. Linux and Windows return explicit
unavailable inventory fields; seven synthetic scenarios cover their prospective
topologies. The existing ATHENA RmlUi frontend is unchanged.

## Build and check

From the ATHENA root, using existing dependencies and build system:

```sh
python3 hardware_palace/scripts/check.py
```

Standalone build, using installed dependencies or the existing cached json/CLI11
headers in the parent checkout:

```sh
python3 hardware_palace/scripts/check.py --standalone --build-dir /private/tmp/hardware-palace-build
```

No dependency installation or download is performed by this package. Native
dependencies are CMake >=3.24, a C++20 compiler, nlohmann/json, CLI11 and OpenSSL 3.
macOS adds system Foundation/Metal frameworks. Python 3.11+ runs contract tests
and the optional CodeJudge bridge; there are no Python runtime dependencies.

## Commands

Run from `~/Athena`:

```sh
./build/athena hardware scan --json > /private/tmp/dev-hardware.json
./build/athena hardware map --snapshot /private/tmp/dev-hardware.json --format html > /private/tmp/dev-hardware.html
./build/athena hardware map --snapshot /private/tmp/dev-hardware.json --format svg > /private/tmp/dev-hardware.svg
./build/athena hardware map --snapshot /private/tmp/dev-hardware.json --format dot
./build/athena hardware inspect memory.ram.0 --snapshot /private/tmp/dev-hardware.json --json
./build/athena hardware inspect cpu.logical.0 --query cache-sharers --snapshot /private/tmp/dev-hardware.json --json
./build/athena hardware inspect --query backends --snapshot /private/tmp/dev-hardware.json --json
./build/athena hardware inspect --query limits --snapshot /private/tmp/dev-hardware.json --json
./build/athena hardware sample --duration-seconds .1 --interval-seconds .02 --json
./build/athena hardware characterize --budget-seconds .3 --max-bytes 4194304 --trials 3 --json
./build/athena hardware compare /private/tmp/dev-hardware.json /private/tmp/dev-hardware.json --json
```

The independent executable is `build/hardware_palace/athena-hardware`; use the
same subcommands without the `hardware` prefix. Basic inventory starts no sampler
or benchmark. Sampling/characterization have hard configuration ceilings and
bounded working storage; Ctrl-C stops them cleanly. Characterization's elapsed
deadline is checked between bounded blocks, so setup/final-block overhead can
slightly exceed its soft wall budget. There is no stress-test/thermal control.

## Synthetic development

```sh
./build/athena hardware scan --fixture single-socket-smt --json
./build/athena hardware map --fixture integrated-gpu --format html > /private/tmp/synthetic-gpu.html
./build/athena hardware sample --fixture unavailable-counters --json
```

Scenarios: single-socket-smt, multi-numa, discrete-gpu, integrated-gpu,
restricted-vm, no-gpu, unavailable-counters. Every fixture value is synthetic or
explicitly unavailable; characterization of a fixture returns unsupported.
See [the example snapshot](fixtures/single-socket-smt.snapshot.json).

## Optional CodeJudge context

```sh
PYTHONPATH=CodeJudge/src:hardware_palace/python python3 -m codejudge analyze CodeJudge/examples/linear.py --hardware-snapshot /private/tmp/dev-hardware.json --format json
```

Optional `--hardware-telemetry FILE` and `--hardware-characterization FILE` attach
separately captured measurements only when the inventory fingerprint matches.
The bridge does not change findings, Big-O, correctness, test outcomes or resource
verdicts. The isolated judge environment remains unknown; collector-visible
hardware/backend capabilities are not silently granted to a candidate runner.

JSON/DOT/SVG and a local HTML zoom/scroll view require no web service or Graphviz.
Each shared cache or memory pool appears once. Unknown fields are visible on
nodes, with full values/units/provenance in hover details; coverage warnings and
optional telemetry have separate HTML layers.

See [architecture](docs/HARDWARE_PALACE_ARCHITECTURE.md),
[schema](docs/HARDWARE_SCHEMA.md), [platform support](docs/PLATFORM_SUPPORT.md),
[CodeJudge bridge](docs/CODEJUDGE_HARDWARE_BRIDGE.md) and
[implementation status](docs/IMPLEMENTATION_STATUS.md).
