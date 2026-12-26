#include "hardware_palace/palace.hpp"
#include <algorithm>
#include <stdexcept>

namespace hardware_palace {
std::vector<std::string> fixture_names() { return {"single-socket-smt", "multi-numa", "discrete-gpu", "integrated-gpu", "restricted-vm", "no-gpu", "unavailable-counters"}; }
Discovery fixture(const std::string &scenario) {
    const auto names = fixture_names();
    if (std::find(names.begin(), names.end(), scenario) == names.end()) throw std::invalid_argument("UNKNOWN_FIXTURE");
    Discovery d; d.os = "synthetic"; d.synthetic = true; d.environment_type = "synthetic"; d.collected_at = "2000-01-01T00:00:00.000000Z";
    d.warnings = {"SYNTHETIC_FIXTURE_NOT_A_MACHINE_MEASUREMENT"};
    auto q = [&](Json value, const std::string &unit = "") { return observed(value, unit, "fixture:"+scenario, "synthetic scenario; not a measurement", "synthetic"); };
    auto missing = [&](const std::string &reason, const std::string &unit = "") { return unavailable(reason, unit, "fixture:"+scenario, "synthetic scenario"); };
    auto node = [&](std::string id, ResourceKind kind, std::string label, Json attrs = Json::object()) { d.resources.push_back({id, kind, label, attrs, "fixture:"+scenario}); };
    auto edge = [&](std::string from, std::string to, Relation relation) { d.relations.push_back({from, to, relation, {"Explicit synthetic fixture relationship; not discovered physical wiring"}}); };
    const bool restricted = scenario == "restricted-vm";
    const int sockets = scenario == "multi-numa" ? 2 : restricted ? 0 : 1;
    const int physical = sockets*2;
    const int logical = restricted ? 2 : physical*2;
    node("host", ResourceKind::host, restricted ? "Synthetic restricted guest" : "Synthetic host",
        {{"architecture", q("fixture-architecture")}, {"logical_processor_count", q(logical, "count")}, {"physical_core_count", restricted ? missing("PHYSICAL_HOST_DETAILS_UNAVAILABLE", "count") : q(physical, "count")}, {"fixture_scenario", q(scenario)}});
    node("environment", ResourceKind::execution_environment, "Synthetic execution environment",
        {{"virtualization", q(restricted ? "guest" : "fixture")}, {"cpu_affinity", q(restricted ? Json::array({0}) : Json(nullptr))}, {"cpu_quota_cores", restricted ? q(0.5) : missing("NOT_CONFIGURED")}, {"memory_limit_bytes", restricted ? q(512ULL*1024*1024, "bytes") : missing("NO_FIXTURE_LIMIT")}, {"compute_backend", q("cpu-native")}});
    // Unknown affinity must carry an explicit reason rather than a known null.
    if (!restricted) d.resources.back().attributes["cpu_affinity"] = missing("NOT_EXPOSED_IN_THIS_SCENARIO");
    edge("host", "environment", Relation::contains);
    node("process.self", ResourceKind::process, "Synthetic process"); edge("environment", "process.self", Relation::contains);
    for (int s = 0; s < sockets; ++s) {
        auto socket = "cpu.socket."+std::to_string(s);
        node(socket, ResourceKind::socket, "Synthetic socket "+std::to_string(s), {{"model", q("Synthetic CPU")}, {"reported_frequency", q(2500000000ULL, "Hz")}, {"instruction_features", q(Json::array({"fixture-scalar"}))}});
        edge("host", socket, Relation::contains);
        for (int c = 0; c < 2; ++c) {
            auto core = "cpu.core."+std::to_string(2*s+c);
            node(core, ResourceKind::physical_core, "Synthetic core "+std::to_string(2*s+c), {{"logical_processor_count", q(2, "count")}}); edge(socket, core, Relation::contains);
            auto cache = "cache.l1."+std::to_string(2*s+c);
            node(cache, ResourceKind::cache, "Synthetic L1 data", {{"level", q(1, "count")}, {"capacity", q(32768, "bytes")}, {"identity_scope", q("one cache instance")}}); edge(core, cache, Relation::contains);
            for (int t = 0; t < 2; ++t) {
                auto processor = "cpu.logical."+std::to_string(4*s+2*c+t);
                node(processor, ResourceKind::logical_processor, "Synthetic logical processor "+std::to_string(4*s+2*c+t), {{"os_index", q(4*s+2*c+t, "count")}});
                edge(core, processor, Relation::contains); edge(processor, cache, Relation::shares_cache);
                edge("environment", processor, Relation::schedules_on);
            }
        }
        auto l2 = "cache.l2."+std::to_string(s);
        node(l2, ResourceKind::cache, "Synthetic shared L2", {{"level", q(2, "count")}, {"capacity", q(524288, "bytes")}, {"identity_scope", q("one shared cache instance")}}); edge(socket, l2, Relation::contains);
        for (int i = 4*s; i < 4*s+4; ++i) edge("cpu.logical."+std::to_string(i), l2, Relation::shares_cache);
    }
    if (restricted) {
        d.warnings.push_back("GUEST_VISIBLE_TOPOLOGY_ONLY_PHYSICAL_HOST_UNKNOWN");
        for (int i = 0; i < logical; ++i) { auto id = "cpu.logical."+std::to_string(i); node(id, ResourceKind::logical_processor, "Guest-visible vCPU "+std::to_string(i), {{"os_index", q(i, "count")}}); edge("host", id, Relation::contains); }
        edge("environment", "cpu.logical.0", Relation::schedules_on);
    }
    const int pools = scenario == "multi-numa" ? 2 : 1;
    for (int i = 0; i < pools; ++i) {
        auto ram = "memory.ram."+std::to_string(i);
        node(ram, ResourceKind::ram_pool, "Synthetic RAM pool "+std::to_string(i), {{"capacity", q((restricted ? 2ULL : 8ULL)*1024*1024*1024, "bytes")}, {"bandwidth", missing("NOT_MEASURED", "bytes/s")}}); edge("host", ram, Relation::contains); edge("process.self", ram, Relation::allocates_from);
        if (pools == 2) { auto numa = "numa."+std::to_string(i); node(numa, ResourceKind::numa_node, "Synthetic NUMA node "+std::to_string(i)); edge("host", numa, Relation::contains); edge(ram, numa, Relation::local_to); for (int j = 4*i; j < 4*i+4; ++j) { edge("cpu.logical."+std::to_string(j), numa, Relation::local_to); edge("cpu.logical."+std::to_string(j), ram, Relation::allocates_from); } }
    }
    if (scenario == "discrete-gpu" || scenario == "integrated-gpu") {
        const bool unified = scenario == "integrated-gpu";
        node("gpu.0", ResourceKind::gpu_device, unified ? "Synthetic integrated GPU" : "Synthetic discrete GPU", {{"memory_type", q(unified ? "shared_system_memory" : "dedicated_vram")}, {"compute_backend", q("fixture-backend-not-executable")}}); edge("host", "gpu.0", Relation::contains);
        if (unified) edge("gpu.0", "memory.ram.0", Relation::allocates_from);
        else { node("memory.vram.0", ResourceKind::gpu_memory_pool, "Synthetic dedicated VRAM", {{"capacity", q(4ULL*1024*1024*1024, "bytes")}}); edge("gpu.0", "memory.vram.0", Relation::contains); edge("gpu.0", "memory.vram.0", Relation::allocates_from); node("bus.0", ResourceKind::interconnect, "Synthetic reported link", {{"link_kind", q("synthetic PCIe")}, {"negotiated_bandwidth", missing("NOT_EXPOSED", "bytes/s")}}); edge("gpu.0", "bus.0", Relation::attached_to); edge("host", "bus.0", Relation::contains); }
    } else d.warnings.push_back("NO_GPU_IN_SYNTHETIC_SCENARIO");
    node("storage.0", ResourceKind::storage_device, "Synthetic storage", {{"capacity", q(256ULL*1024*1024*1024, "bytes")}, {"capacity_scope", q("synthetic device capacity")}, {"media_type", q("synthetic SSD")}}); edge("host", "storage.0", Relation::contains);
    if (scenario == "unavailable-counters") d.warnings.push_back("COUNTERS_UNAVAILABLE_IN_SYNTHETIC_SCENARIO");
    return d;
}
} // namespace hardware_palace
