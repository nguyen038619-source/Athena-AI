#include "hardware_palace/palace.hpp"
#include <chrono>
#include <cmath>
#include <stdexcept>
#include <thread>

namespace hardware_palace {
Json NativeTelemetryProvider::sample(const SamplingOptions &options, std::stop_token stop) const {
    if (!std::isfinite(options.duration_seconds) || options.duration_seconds < 0.02 || options.duration_seconds > 5 || !std::isfinite(options.interval_seconds) || options.interval_seconds < 0.02 || options.interval_seconds > options.duration_seconds) throw std::invalid_argument("INVALID_SAMPLING_BUDGET");
    using Clock = std::chrono::steady_clock;
    const auto start = Clock::now(), deadline = start + std::chrono::duration_cast<Clock::duration>(std::chrono::duration<double>(options.duration_seconds));
    Json samples = Json::array(), previous = nullptr;
    auto next = start;
    while (!stop.stop_requested()) {
        auto raw = platform_counters();
        Json utilization = unavailable("BASELINE_REQUIRED", "percent", "host_statistics:CPU tick differences", "system-visible CPU aggregate; not per-function or candidate utilization");
        if (previous.is_array() && raw["cpu_ticks"]["value"].is_array()) {
            const auto current = raw["cpu_ticks"]["value"];
            std::uint64_t total = 0, idle = 0;
            for (int i = 0; i < 4; ++i) { const std::uint32_t delta = static_cast<std::uint32_t>(current[i].get<std::uint32_t>() - previous[i].get<std::uint32_t>()); total += delta; if (i == 2) idle = delta; }
            utilization = total ? observed(100.0*(total-idle)/total, "percent", "host_statistics:CPU tick differences", "system-visible CPU aggregate; not per-function or candidate utilization", "measured") : unavailable("NO_COUNTER_PROGRESS", "percent", "host_statistics:CPU tick differences", "system-visible CPU aggregate");
        } else if (raw["cpu_ticks"]["value"].is_null()) utilization = unavailable("COUNTER_ACCESS_UNAVAILABLE", "percent", "host_statistics:CPU tick differences", "system-visible CPU");
        previous = raw["cpu_ticks"]["value"];
        Json metrics = {{"cpu_utilization", utilization}, {"process_rss", raw["process_rss"]}, {"estimated_available_memory", raw["estimated_available_memory"]}, {"gpu_utilization", unavailable("GPU_COUNTER_ADAPTER_UNAVAILABLE", "percent", "counter capability detection", "GPU device")}, {"gpu_memory_usage", unavailable("GPU_COUNTER_ADAPTER_UNAVAILABLE", "bytes", "counter capability detection", "GPU device")}, {"temperature", unavailable("SUPPORTED_TEMPERATURE_COUNTER_UNAVAILABLE", "", "counter capability detection", "device")}, {"current_cpu_frequency", unavailable("LIVE_FREQUENCY_COUNTER_UNAVAILABLE", "Hz", "counter capability detection", "CPU device")}};
        const auto now = timestamp();
        for (auto &metric : metrics) { metric["observed_at"] = now; if (metric["status"] == "reported") metric["status"] = "measured"; }
        samples.push_back({{"observed_at", now}, {"metrics", metrics}});
        if (Clock::now() >= deadline) break;
        next = std::min(deadline, next + std::chrono::duration_cast<Clock::duration>(std::chrono::duration<double>(options.interval_seconds)));
        while (!stop.stop_requested() && Clock::now() < next) std::this_thread::sleep_for(std::min(std::chrono::duration_cast<std::chrono::milliseconds>(next-Clock::now()), std::chrono::milliseconds(5)));
    }
    return {{"schema_version", schema_version}, {"status", stop.stop_requested() ? "cancelled" : "completed"}, {"scope", "collector process and system-visible counters only; no candidate/per-function inference"}, {"duration_seconds", std::chrono::duration<double>(Clock::now()-start).count()}, {"samples", samples}};
}
} // namespace hardware_palace
