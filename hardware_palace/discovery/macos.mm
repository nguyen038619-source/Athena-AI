#include "hardware_palace/palace.hpp"
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <mach/mach.h>
#include <sys/mount.h>
#include <sys/resource.h>
#include <sys/sysctl.h>
#include <sys/utsname.h>
#include <algorithm>
#include <cerrno>
#include <cstring>
#include <limits>

namespace hardware_palace {
namespace {
Json numeric(const std::string &key, const std::string &unit, const std::string &scope = "OS-reported visible topology") {
    unsigned char bytes[8]{}; std::size_t size = sizeof(bytes);
    if (sysctlbyname(key.c_str(), bytes, &size, nullptr, 0) != 0) return unavailable(errno == EPERM || errno == EACCES ? "ACCESS_DENIED" : "SYSCTL_NOT_EXPOSED", unit, "sysctl:"+key, scope);
    std::uint64_t value = 0;
    if (size == 4) { std::uint32_t small; std::memcpy(&small, bytes, 4); value = small; }
    else if (size == 8) std::memcpy(&value, bytes, 8);
    else return unavailable("UNSUPPORTED_SYSCTL_TYPE", unit, "sysctl:"+key, scope);
    return observed(value, unit, "sysctl:"+key, scope);
}
Json text(const std::string &key) {
    char buffer[4096]{}; std::size_t size = sizeof(buffer);
    if (sysctlbyname(key.c_str(), buffer, &size, nullptr, 0) != 0 || size == 0 || size > sizeof(buffer)) return unavailable("SYSCTL_NOT_EXPOSED", "", "sysctl:"+key);
    return observed(std::string(buffer, strnlen(buffer, size)), "", "sysctl:"+key);
}
std::uint64_t count(const Json &value) { return value.at("value").is_number_unsigned() ? value.at("value").get<std::uint64_t>() : 0; }
Json positive(const std::string &key, const std::string &unit, const std::string &scope = "OS-reported visible topology") { auto value = numeric(key, unit, scope); return !value["value"].is_null() && count(value) == 0 ? unavailable("ZERO_IS_NOT_VALID_FOR_THIS_INVENTORY_FIELD", unit, "sysctl:"+key, scope) : value; }
void link(Discovery &d, const std::string &from, const std::string &to, Relation relation, const std::string &evidence) { d.relations.push_back({from, to, relation, {evidence}}); }
}
Discovery discover_macos() {
    Discovery d; d.os = "macos"; d.collected_at = timestamp();
    const auto logical = positive("hw.logicalcpu", "count"), physical = positive("hw.physicalcpu", "count"), sockets = positive("hw.packages", "count");
    struct utsname system{}; const bool uname_ok = uname(&system) == 0;
    auto hypervisor = numeric("kern.hv_vmm_present", "count");
    const bool guest = hypervisor["value"].is_number() && hypervisor["value"].get<unsigned>() == 1;
    d.environment_type = guest ? "virtual_machine" : "unknown";
    d.warnings = {"VISIBLE_TOPOLOGY_ONLY_PHYSICAL_HOST_IDENTITY_NOT_ESTABLISHED", "MACOS_CORE_TO_LOGICAL_MAPPING_NOT_EXPOSED", "CACHE_MEMBERSHIP_AND_INSTANCE_COUNTS_NOT_EXPOSED", "NUMA_LOCALITY_NOT_EXPOSED", "NO_PHYSICAL_INTERCONNECT_WIRING_INFERRED"};
    auto add = [&](std::string id, ResourceKind kind, std::string label, Json attrs = Json::object(), std::string source = "macOS supported system APIs") { d.resources.push_back({id, kind, label, attrs, source}); };
    add("host", ResourceKind::host, "Visible execution host", {{"architecture", uname_ok ? observed(std::string(system.machine), "", "uname.machine") : unavailable("UNAME_FAILED", "", "uname.machine")}, {"os_release", uname_ok ? observed(std::string(system.release), "", "uname.release") : unavailable("UNAME_FAILED", "", "uname.release")}, {"hardware_model", text("hw.model")}, {"logical_processor_count", logical}, {"physical_core_count", physical}, {"socket_count", sockets}, {"identity_scope", observed("OS-visible counts; physical host wiring not established", "", "collector policy")}});
    Json address_limit = unavailable("RLIMIT_AS_UNAVAILABLE", "bytes", "getrlimit:RLIMIT_AS");
    struct rlimit limit{};
    if (getrlimit(RLIMIT_AS, &limit) == 0) address_limit = limit.rlim_cur == RLIM_INFINITY ? unavailable("UNBOUNDED_BY_RLIMIT_AS_NOT_A_PHYSICAL_MEMORY_GUARANTEE", "bytes", "getrlimit:RLIMIT_AS") : observed(static_cast<std::uint64_t>(limit.rlim_cur), "bytes", "getrlimit:RLIMIT_AS", "collector-process virtual address space limit");
    add("environment", ResourceKind::execution_environment, guest ? "Reported virtual machine environment" : "Execution environment (virtualization unknown)", {{"virtualization_flag", hypervisor}, {"cpu_affinity", unavailable("NO_SUPPORTED_PROCESS_AFFINITY_MASK_API", "", "macOS APIs")}, {"cpu_quota_cores", unavailable("NOT_EXPOSED", "", "macOS APIs")}, {"memory_limit_bytes", unavailable("EFFECTIVE_PHYSICAL_MEMORY_LIMIT_NOT_EXPOSED", "bytes", "macOS APIs")}, {"address_space_limit_bytes", address_limit}, {"compute_backend", observed("cpu-native", "", "compiled native collector", "collector process; candidate runner access not established")}});
    link(d, "host", "environment", Relation::contains, "Current process execution context; not physical wiring");
    add("process.self", ResourceKind::process, "Collector process", {{"identity", observed("current collector process; PID/user omitted", "", "collector privacy policy")}}); link(d, "environment", "process.self", Relation::contains, "Current collector process belongs to this execution environment");
    Json features = Json::object();
    for (const auto *key : {"hw.optional.neon", "hw.optional.arm.FEAT_DotProd", "hw.optional.arm.FEAT_FP16", "hw.optional.avx2_0", "hw.optional.sse4_2"}) features[key] = numeric(key, "count");
    d.resources.front().attributes["cpu_model"] = text("machdep.cpu.brand_string");
    d.resources.front().attributes["instruction_features"] = observed(features, "", "allowlisted sysctl capability keys", "global visible CPU capabilities; individual logical-processor assignment not exposed");
    const auto package_count = std::min<std::uint64_t>(count(sockets), 64);
    if (count(sockets) > 64 || count(logical) > 1024 || count(physical) > 1024) d.warnings.push_back("TOPOLOGY_ENUMERATION_CAPPED");
    for (std::uint64_t i = 0; i < package_count; ++i) {
        const auto id = "cpu.socket."+std::to_string(i);
        add(id, ResourceKind::socket, "Visible socket ordinal "+std::to_string(i), {{"cpu_model", text("machdep.cpu.brand_string")}, {"vendor", text("machdep.cpu.vendor")}, {"reported_frequency", positive("hw.cpufrequency", "Hz", "OS-reported nominal frequency; not live clock")}, {"instruction_features", observed(features, "", "allowlisted sysctl capability keys")}, {"identity_scope", observed("count-derived ordinal, not an OS physical identity; global CPU model, not per-socket identity", "", "sysctl:hw.packages")}});
        link(d, "host", id, Relation::contains, "hw.packages visible count; no socket-to-core assignment inferred");
    }
    for (std::uint64_t i = 0; i < std::min<std::uint64_t>(count(physical), 1024); ++i) { auto id = "cpu.core."+std::to_string(i); add(id, ResourceKind::physical_core, "Visible core ordinal "+std::to_string(i)+" (mapping unknown)", {{"identity_scope", observed("count-derived placeholder; no physical identity or sibling mapping", "", "sysctl:hw.physicalcpu")}, {"socket_id", unavailable("SOCKET_TO_CORE_MAPPING_NOT_EXPOSED", "", "macOS topology APIs")}}); link(d, "host", id, Relation::contains, "Visible core count only; no socket or logical-processor relationship inferred"); }
    for (std::uint64_t i = 0; i < std::min<std::uint64_t>(count(logical), 1024); ++i) { auto id = "cpu.logical."+std::to_string(i); add(id, ResourceKind::logical_processor, "Visible logical ordinal "+std::to_string(i), {{"identity_scope", observed("count-derived visible ordinal; exact core/cache/affinity identity unknown", "", "sysctl:hw.logicalcpu")}, {"physical_core_id", unavailable("CORE_SIBLING_MAPPING_NOT_EXPOSED", "", "macOS topology APIs")}, {"cache_membership", unavailable("CACHE_MEMBERSHIP_NOT_EXPOSED", "", "macOS topology APIs")}}); link(d, "host", id, Relation::contains, "Visible logical processor count; no physical wiring inferred"); }
    for (const auto &[key, label, level] : std::vector<std::tuple<std::string, std::string, int>>{{"hw.l1dcachesize", "Reported L1 data descriptor", 1}, {"hw.l1icachesize", "Reported L1 instruction descriptor", 1}, {"hw.l2cachesize", "Reported L2 descriptor", 2}, {"hw.l3cachesize", "Reported L3 descriptor", 3}}) {
        auto capacity = numeric(key, "bytes", "reported cache-size descriptor; instance/class identity, sharing and aggregate semantics unspecified");
        if (capacity["value"].is_number() && capacity["value"].get<std::uint64_t>() == 0) capacity = unavailable("NOT_REPORTED_OR_ABSENT", "bytes", "sysctl:"+key);
        const auto id = "cache.descriptor."+key.substr(3);
        add(id, ResourceKind::cache, label, {{"level", observed(level, "count", "sysctl:"+key)}, {"capacity", capacity}, {"instance_count", unavailable("CACHE_INSTANCES_NOT_ENUMERATED", "count", "macOS APIs")}, {"identity_scope", observed("reported_descriptor_not_an_enumerated_physical_instance", "", "collector policy")}});
        link(d, "host", id, Relation::contains, "Reported cache-level descriptor; logical membership unknown");
    }
    add("memory.ram.0", ResourceKind::ram_pool, "OS-visible system memory", {{"capacity", positive("hw.memsize", "bytes")}, {"bandwidth", unavailable("NOT_MEASURED", "bytes/s", "inventory policy")}, {"available_bytes", unavailable("VOLATILE_AVAILABILITY_IS_SEPARATE_TELEMETRY", "bytes", "inventory policy")}}); link(d, "host", "memory.ram.0", Relation::contains, "hw.memsize OS-visible memory; not independently verified host physical capacity"); link(d, "process.self", "memory.ram.0", Relation::allocates_from, "OS system allocation pool; actual allocatable capacity subject to process/environment limits");
    struct statfs fs{};
    Json fs_capacity = unavailable("STATFS_UNAVAILABLE", "bytes", "statfs(root)"); Json fs_type = unavailable("STATFS_UNAVAILABLE", "", "statfs(root)");
    if (statfs("/", &fs) == 0 && fs.f_bsize > 0 && fs.f_blocks <= std::numeric_limits<std::uint64_t>::max()/static_cast<std::uint64_t>(fs.f_bsize)) { fs_capacity = observed(static_cast<std::uint64_t>(fs.f_blocks)*fs.f_bsize, "bytes", "statfs(root)", "logical root filesystem capacity; not physical device capacity"); fs_type = observed(std::string(fs.f_fstypename), "", "statfs(root)"); }
    add("storage.root-filesystem", ResourceKind::storage_device, "Visible root filesystem (logical view)", {{"capacity", fs_capacity}, {"filesystem_type", fs_type}, {"media_type", unavailable("PHYSICAL_MEDIA_TYPE_NOT_EXPOSED_BY_STATFS", "", "statfs(root)")}, {"capacity_scope", observed("logical filesystem, not device wiring or SSD capacity", "", "collector policy")}}); link(d, "host", "storage.root-filesystem", Relation::contains, "Root filesystem visible to this process; no underlying device or bus inferred");
    @autoreleasepool {
        NSArray<id<MTLDevice>> *devices = MTLCopyAllDevices();
        if (!devices || devices.count == 0) d.warnings.push_back("NO_METAL_DEVICES_VISIBLE_NOT_PROOF_OF_NO_PHYSICAL_GPU");
        std::vector<id<MTLDevice>> sorted; for (id<MTLDevice> device in devices) sorted.push_back(device);
        std::stable_sort(sorted.begin(), sorted.end(), [](id<MTLDevice> a, id<MTLDevice> b) { return [a.name compare:b.name] == NSOrderedAscending; });
        for (std::size_t i = 0; i < sorted.size(); ++i) {
            id<MTLDevice> device = sorted[i]; const auto id = "gpu."+std::to_string(i); bool unified = false; bool exposed = false;
            if (@available(macOS 10.15, *)) { unified = device.hasUnifiedMemory; exposed = true; }
            Json memory_type = exposed ? observed(unified ? "shared_system_memory" : "dedicated_memory", "", "Metal.hasUnifiedMemory") : unavailable("API_VERSION_UNAVAILABLE", "", "Metal.hasUnifiedMemory");
            add(id, ResourceKind::gpu_device, std::string(device.name.UTF8String ?: "Visible Metal GPU"), {{"memory_type", memory_type}, {"compute_backend", observed("Metal", "", "MTLCopyAllDevices", "collector-visible device; candidate runner permissions/backend not established")}, {"recommended_working_set_bytes", observed(static_cast<std::uint64_t>(device.recommendedMaxWorkingSetSize), "bytes", "Metal.recommendedMaxWorkingSetSize", "recommended threshold, not VRAM capacity or measured throughput")}, {"max_buffer_bytes", observed(static_cast<std::uint64_t>(device.maxBufferLength), "bytes", "Metal.maxBufferLength", "single-buffer API limit; not total memory")}});
            link(d, "host", id, Relation::contains, "Metal-visible device enumeration; no physical socket or interconnect topology inferred");
            if (exposed && unified) link(d, id, "memory.ram.0", Relation::allocates_from, "Metal.hasUnifiedMemory reports shared CPU/GPU system memory; RAM capacity represented only once");
            else { auto memory = "memory.gpu."+std::to_string(i); add(memory, ResourceKind::gpu_memory_pool, "GPU memory pool (capacity unknown)", {{"capacity", unavailable("DEDICATED_MEMORY_CAPACITY_NOT_EXPOSED_BY_THIS_ADAPTER", "bytes", "Metal inventory adapter")}}); link(d, id, memory, Relation::contains, "Device memory association; dedicated size not inferred from recommended working set"); link(d, id, memory, Relation::allocates_from, "Device-associated memory pool, capacity unknown"); }
        }
        [devices release];
    }
    return d;
}
Json counters_macos() {
    Json result = Json::object();
    host_cpu_load_info_data_t cpu{}; mach_msg_type_number_t cpu_count = HOST_CPU_LOAD_INFO_COUNT;
    const auto host = mach_host_self();
    if (host_statistics(host, HOST_CPU_LOAD_INFO, reinterpret_cast<host_info_t>(&cpu), &cpu_count) == KERN_SUCCESS) result["cpu_ticks"] = observed(Json::array({cpu.cpu_ticks[CPU_STATE_USER], cpu.cpu_ticks[CPU_STATE_SYSTEM], cpu.cpu_ticks[CPU_STATE_IDLE], cpu.cpu_ticks[CPU_STATE_NICE]}), "", "host_statistics:HOST_CPU_LOAD_INFO", "system-visible cumulative CPU ticks");
    else result["cpu_ticks"] = unavailable("COUNTER_ACCESS_UNAVAILABLE", "", "host_statistics:HOST_CPU_LOAD_INFO", "system-visible CPU");
    mach_task_basic_info_data_t task{}; mach_msg_type_number_t task_count = MACH_TASK_BASIC_INFO_COUNT;
    if (task_info(mach_task_self(), MACH_TASK_BASIC_INFO, reinterpret_cast<task_info_t>(&task), &task_count) == KERN_SUCCESS) result["process_rss"] = observed(static_cast<std::uint64_t>(task.resident_size), "bytes", "task_info:MACH_TASK_BASIC_INFO", "collector process resident size; not a CodeJudge candidate or process tree");
    else result["process_rss"] = unavailable("COUNTER_ACCESS_UNAVAILABLE", "bytes", "task_info:MACH_TASK_BASIC_INFO", "collector process");
    vm_statistics64_data_t vm{}; mach_msg_type_number_t vm_count = HOST_VM_INFO64_COUNT; vm_size_t page_size = 0;
    if (host_page_size(host, &page_size) == KERN_SUCCESS && host_statistics64(host, HOST_VM_INFO64, reinterpret_cast<host_info64_t>(&vm), &vm_count) == KERN_SUCCESS) result["estimated_available_memory"] = observed((static_cast<std::uint64_t>(vm.free_count)+vm.inactive_count)*page_size, "bytes", "host_statistics64:HOST_VM_INFO64", "estimate: free+inactive pages; speculative pages not added separately; not guaranteed allocatable memory");
    else result["estimated_available_memory"] = unavailable("COUNTER_ACCESS_UNAVAILABLE", "bytes", "host_statistics64:HOST_VM_INFO64", "system-visible memory");
    mach_port_deallocate(mach_task_self(), host);
    return result;
}
} // namespace hardware_palace
