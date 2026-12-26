# Platform support and PC migration

| Platform | Native inventory | Telemetry | Characterization |
|---|---|---|---|
| macOS | Implemented: allowlisted sysctl, uname, statfs, getrlimit, Metal visibility/capabilities | System CPU ticks, collector RSS, estimated free+inactive memory; optional counters explicitly unavailable | Bounded CPU source operations, scalar sequential reads, dependent-load pointer chase |
| Linux | Adapter stub; explicit unknown inventory, no guessed host topology | Unavailable | Native standard-C++ loops can run if built; platform inventory remains unavailable |
| Windows | Adapter stub; explicit unknown inventory | Unavailable | Compiler/build portability unverified |
| Synthetic fixtures | Seven explicit scenarios, including SMT/NUMA/discrete/unified/restricted guests | Synthetic or unavailable, never measured | Unsupported; no fake timings |

Only arm64 macOS has been built and executed in this implementation. Other
platforms are not claimed to support real hardware discovery yet. No administrator
permissions, vendor SDK installation, hardware configuration or model downloads
are required for the macOS basic scan.

## macOS interpretation

CPU brand/vendor/frequency/features use allowlisted sysctl keys; unsupported keys
stay null. Separate physical/logical counts never become a guessed SMT mapping.
Count-derived ordinals and global cache-size descriptors have explicit identity
limits. No logical core/cache/socket membership, NUMA or bus wiring is invented.
Guest detection reports a positive exposed hypervisor flag; absence/denial is not
proof of bare metal. Affinity/quotas/effective physical memory limits are unknown
when supported APIs do not expose them. RLIMIT_AS is only virtual address space.

Metal device enumeration and hasUnifiedMemory establish collector-visible device
capability and shared-memory semantics. recommendedMaxWorkingSetSize is an
approximate working-set recommendation, not VRAM capacity. A visible Metal device
does not prove an isolated judge can access it. No visible devices is not proof
that no physical GPU exists. Dedicated VRAM totals and GPU counters remain
unavailable in this adapter. No registry ID/serial is collected.

Root statfs reports only filesystem type/total logical capacity; media type,
physical device layout and negotiated links remain unknown. Memory availability
telemetry estimates free+inactive pages and does not guarantee allocation success.
Temperature/live-frequency/GPU-utilization counters are explicitly unavailable.
System CPU counters never become per-function cache misses or model bottlenecks.

Primary API references: [sysctl manual](https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man3/sysctlbyname.3.html),
[Metal unified memory](https://developer.apple.com/documentation/metal/mtldevice/hasunifiedmemory),
[Metal working set](https://developer.apple.com/documentation/metal/mtldevice/recommendedmaxworkingsetsize),
[Darwin Mach interfaces](https://github.com/apple-oss-distributions/xnu/tree/main/osfmk/mach).
The implementation also compiles against the installed SDK headers rather than
shell-parsing localized OS tool output.

## Migration checklist for the target PC

1. Do not treat this development Mac snapshot as target-PC hardware.
2. Identify the PC's OS and virtualization/container/sandbox environment.
3. Implement/validate that platform's native adapter: Linux documented sysfs/procfs
   and affinity/cgroup limits; Windows documented processor/memory topology and
   DXGI/vendor-supported GPU capability APIs. Fixtures are development aids only.
4. Build with installed dependencies; no automatic or privileged installs.
5. Re-scan on the PC and cross-check counts/capacities against its supported OS tools.
6. Record inaccessible host details, affinity, CPU quotas and memory limits. Keep
   guest-visible topology distinct from physical host details.
7. Collect optional telemetry only on explicit request. Re-characterize modest
   workload sizes there; do not transfer the Mac's measured constants to the PC.
8. Inspect JSON and local SVG/HTML, verify shared-resource deduplication and retain
   the new immutable fingerprint for CodeJudge. Independently establish the actual
   isolated judge environment; the collector's access does not authorize it.
