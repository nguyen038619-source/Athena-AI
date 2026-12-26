#include "hardware_palace/palace.hpp"
#include <stdexcept>
#if defined(__unix__) || defined(__APPLE__)
#include <sys/resource.h>
#include <sys/utsname.h>
#endif
#ifdef __linux__
#include <fstream>
#include <unistd.h>
#endif

namespace hardware_palace {
#ifdef __APPLE__
Discovery discover_macos();
Json counters_macos();
#endif
Discovery discover() {
#ifdef __APPLE__
    return discover_macos();
#else
    Discovery d; d.collected_at = timestamp();
#ifdef __linux__
    d.os = "linux";
#elif defined(_WIN32)
    d.os = "windows";
#else
    d.os = "unknown";
#endif
    d.environment_type = "unknown";
    d.warnings = {"NATIVE_ADAPTER_NOT_IMPLEMENTED_ON_THIS_PLATFORM", "USE_EXPLICIT_SYNTHETIC_FIXTURES_FOR_GRAPH_DEVELOPMENT", "PHYSICAL_HOST_TOPOLOGY_UNAVAILABLE"};
    d.resources.push_back({"host", ResourceKind::host, "Visible execution host", {{"hardware_inventory", unavailable("PLATFORM_ADAPTER_UNAVAILABLE", "", "capability detection")}}, "platform capability detection"});
    d.resources.push_back({"environment", ResourceKind::execution_environment, "Execution environment", {{"limits", unavailable("PLATFORM_ADAPTER_UNAVAILABLE", "", "capability detection")}}, "platform capability detection"});
    d.relations.push_back({"host", "environment", Relation::contains, {"Collector executes in this environment; physical host details unknown"}});
    return d;
#endif
}
Json platform_counters() {
#ifdef __APPLE__
    return counters_macos();
#else
    auto result = Json::object();
    for (const auto *key : {"cpu_ticks", "process_rss", "estimated_available_memory"}) result[key] = unavailable("PLATFORM_COUNTER_UNAVAILABLE", std::string(key) == "cpu_ticks" ? "count" : "bytes", "platform capability detection");
    return result;
#endif
}
} // namespace hardware_palace
