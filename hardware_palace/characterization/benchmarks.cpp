#include "hardware_palace/palace.hpp"
#include "hardware_palace/build_config.hpp"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <numeric>
#include <random>
#include <stdexcept>

namespace hardware_palace {
namespace {
using Clock = std::chrono::steady_clock;
double median(std::vector<double> values) { std::sort(values.begin(), values.end()); const auto n = values.size(); return n%2 ? values[n/2] : (values[n/2-1]+values[n/2])/2; }
Json summarize(const std::string &name, const std::string &unit, const std::string &scope, Json runs, bool cancelled) {
    std::vector<double> values; for (const auto &run : runs) if (run["status"] == "measured") values.push_back(run["value"].get<double>());
    Json value = nullptr, dispersion = nullptr;
    if (!values.empty()) { value = median(values); std::vector<double> deviations; for (double v : values) deviations.push_back(std::abs(v-value.get<double>())); dispersion = median(deviations); }
    return {{"name", name}, {"unit", unit}, {"scope", scope}, {"status", values.empty() ? "unavailable" : "measured"}, {"reason", values.empty() ? Json(cancelled ? "CANCELLED" : "BUDGET_EXHAUSTED") : Json(nullptr)}, {"median", value}, {"median_absolute_deviation", dispersion}, {"sample_count", values.size()}, {"raw_observations", runs}, {"method", "steady_clock; one discarded warmup; all completed trials retained; no outlier removal"}};
}
}
Json NativeCharacterizationProvider::characterize(const CharacterizationOptions &options, std::stop_token stop) const {
    if (!std::isfinite(options.budget_seconds) || options.budget_seconds < 0.03 || options.budget_seconds > 5 || options.max_bytes < 4096 || options.max_bytes > 64ULL*1024*1024 || options.trials < 3 || options.trials > 9) throw std::invalid_argument("INVALID_CHARACTERIZATION_BUDGET");
    const auto start = Clock::now(), deadline = start + std::chrono::duration_cast<Clock::duration>(std::chrono::duration<double>(options.budget_seconds));
    const auto slice = std::chrono::duration<double>(options.budget_seconds/(3.0*(options.trials+1)));
    Json metrics = Json::array();
    auto expired = [&] { return stop.stop_requested() || Clock::now() >= deadline; };
    std::uint64_t checksum = 1;
    for (const auto &task : {std::string("sequential_read"), std::string("pointer_chase"), std::string("cpu_compute")}) {
        Json runs = Json::array();
        std::vector<std::uint64_t> memory;
        std::vector<std::uint32_t> next, permutation;
        if (!expired() && task == "sequential_read") memory.assign(options.max_bytes/sizeof(std::uint64_t), 1);
        if (!expired() && task == "pointer_chase") {
            const auto n = static_cast<std::uint32_t>(options.max_bytes/(2*sizeof(std::uint32_t)));
            permutation.resize(n); next.resize(n); std::iota(permutation.begin(), permutation.end(), 0U);
            std::mt19937 random(options.seed); std::shuffle(permutation.begin(), permutation.end(), random);
            for (std::uint32_t i = 0; i < n; ++i) next[permutation[i]] = permutation[(i+1)%n];
        }
        for (int trial = -1; trial < options.trials && !expired(); ++trial) {
            const auto begin = Clock::now(); const auto end = std::min(deadline, begin+std::chrono::duration_cast<Clock::duration>(slice));
            std::uint64_t count = 0, x = checksum;
            do {
                if (task == "sequential_read") { const volatile std::uint64_t *values = memory.data(); for (std::size_t i = 0; i < memory.size(); ++i) x += values[i]; count += memory.size()*sizeof(std::uint64_t); }
                else if (task == "pointer_chase") { const volatile std::uint32_t *values = next.data(); std::uint32_t index = static_cast<std::uint32_t>(x%next.size()); for (int i = 0; i < 4096; ++i) index = values[index]; x = index; count += 4096; }
                else { for (int i = 0; i < 4096; ++i) x = x*1664525ULL+1013904223ULL; count += 8192; }
            } while (!stop.stop_requested() && Clock::now() < end);
            const auto elapsed = std::chrono::duration<double>(Clock::now()-begin).count(); checksum ^= x;
            if (trial >= 0 && elapsed > 0 && count > 0) runs.push_back({{"trial", trial}, {"status", stop.stop_requested() ? "cancelled" : "measured"}, {"elapsed_seconds", elapsed}, {"work_units", count}, {"value", task == "pointer_chase" ? elapsed/count : count/elapsed}, {"checksum", x}, {"observed_at", timestamp()}});
        }
        const auto scope = task == "sequential_read" ? "process-local warm working-set scalar volatile reads; cache hierarchy unseparated; not DRAM peak bandwidth" : task == "pointer_chase" ? "process-local dependent-load loop; includes loop/cache/TLB overhead; not isolated DRAM latency" : "unsigned LCG source operations (multiply+add); not CPU FLOPS or retired hardware instructions";
        auto summary = summarize(task, task == "pointer_chase" ? "seconds" : task == "sequential_read" ? "bytes/s" : "operations/s", scope, runs, stop.stop_requested());
        summary["working_set_bytes"] = task == "sequential_read" ? memory.size()*sizeof(std::uint64_t) : task == "pointer_chase" ? next.size()*sizeof(std::uint32_t) : 0;
        summary["censored_samples"] = std::count_if(runs.begin(), runs.end(), [](const Json &run) { return run["status"] != "measured"; });
        metrics.push_back(summary);
    }
    metrics.push_back({{"name", "gpu_transfer_compute"}, {"unit", nullptr}, {"scope", "GPU device; no measurement backend integrated"}, {"status", "unavailable"}, {"reason", "GPU_CHARACTERIZATION_NOT_IMPLEMENTED"}, {"value", nullptr}});
    return {{"schema_version", schema_version}, {"status", stop.stop_requested() ? "cancelled" : "completed"}, {"observed_at", timestamp()}, {"budget_seconds", options.budget_seconds}, {"elapsed_seconds", std::chrono::duration<double>(Clock::now()-start).count()}, {"max_allocation_bytes", options.max_bytes}, {"allocation_limit_scope", "benchmark working buffers only; not total collector RSS/framework or reporting overhead"}, {"seed", options.seed}, {"requested_trials", options.trials}, {"warmups_per_task", 1}, {"compiler", HP_COMPILER}, {"compiler_flags", HP_BUILD_FLAGS}, {"build_type", HP_BUILD_TYPE}, {"backend", "native C++ standard library; operator-owned bounded loops"}, {"metrics", metrics}, {"checksum", checksum}, {"limitations", {"Soft elapsed budget checked between bounded blocks; allocation/setup and the final block can exceed it slightly.", "Working set capped; measurements do not predict arbitrary program performance or establish a bottleneck.", "No advertised bandwidth/FLOPS, cache-miss counts or temperatures are presented as measurements."}}};
}
} // namespace hardware_palace
