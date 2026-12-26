#pragma once
#include <nlohmann/json.hpp>
#include <CLI/CLI.hpp>
#include <cstdint>
#include <memory>
#include <stop_token>
#include <string>
#include <vector>

namespace hardware_palace {
using Json = nlohmann::json;
inline constexpr const char *schema_version = "1.0.0";
inline constexpr const char *collector_version = "0.1.0";
enum class ResourceKind { host, socket, physical_core, logical_processor, cache, numa_node, ram_pool,
    gpu_device, gpu_memory_pool, storage_device, interconnect, process, execution_environment };
enum class Relation { contains, shares_cache, attached_to, local_to, reachable_via, schedules_on, allocates_from };
std::string name(ResourceKind);
std::string name(Relation);
std::string timestamp();
Json observed(Json value, std::string unit, std::string source, std::string scope = "visible execution environment", std::string status = "reported");
Json unavailable(std::string reason, std::string unit, std::string source, std::string scope = "visible execution environment");
std::uint64_t convert_bytes(std::uint64_t value, const std::string &unit);
double convert_quantity(double value, const std::string &from, const std::string &to);

struct ResourceFact {
    std::string id;
    ResourceKind kind;
    std::string label;
    Json attributes = Json::object();
    std::string source = "fixture";
};
struct RelationFact {
    std::string source, destination;
    Relation relation;
    std::vector<std::string> evidence;
    Json capacity = nullptr, latency = nullptr;
};
struct Discovery {
    std::string os, environment_type = "unknown", collected_at;
    bool synthetic = false;
    std::vector<ResourceFact> resources;
    std::vector<RelationFact> relations;
    std::vector<std::string> warnings;
};
class Snapshot {
    Json data_;
public:
    explicit Snapshot(Json data);
    const Json &json() const { return data_; }
    std::string id() const { return data_.at("snapshot_id"); }
    std::string inventory_hash() const { return data_.at("inventory_hash"); }
};
void validate(const Json &);
std::string canonical_inventory(const Json &);
std::string inventory_hash(const Json &);
Snapshot construct_graph(const Discovery &);
Snapshot load_snapshot(const std::string &path);
Json compare(const Snapshot &, const Snapshot &);
Discovery discover();
Discovery fixture(const std::string &scenario);
std::vector<std::string> fixture_names();

class HardwareSnapshotProvider {
public:
    virtual ~HardwareSnapshotProvider() = default;
    virtual std::shared_ptr<const Snapshot> snapshot() const = 0;
};
class NativeSnapshotProvider final : public HardwareSnapshotProvider {
public:
    std::shared_ptr<const Snapshot> snapshot() const override;
};
class FixtureSnapshotProvider final : public HardwareSnapshotProvider {
    std::string scenario_;
public:
    explicit FixtureSnapshotProvider(std::string scenario) : scenario_(std::move(scenario)) {}
    std::shared_ptr<const Snapshot> snapshot() const override { return std::make_shared<const Snapshot>(construct_graph(fixture(scenario_))); }
};
struct SamplingOptions { double duration_seconds = 0.2, interval_seconds = 0.05; };
struct CharacterizationOptions { double budget_seconds = 0.3; std::uint64_t max_bytes = 4 * 1024 * 1024; int trials = 3; std::uint32_t seed = 42; };
class TelemetryProvider {
public:
    virtual ~TelemetryProvider() = default;
    virtual Json sample(const SamplingOptions &, std::stop_token = {}) const = 0;
};
class NativeTelemetryProvider final : public TelemetryProvider {
public:
    Json sample(const SamplingOptions &, std::stop_token = {}) const override;
};
class CharacterizationProvider {
public:
    virtual ~CharacterizationProvider() = default;
    virtual Json characterize(const CharacterizationOptions &, std::stop_token = {}) const = 0;
};
class NativeCharacterizationProvider final : public CharacterizationProvider {
public:
    Json characterize(const CharacterizationOptions &, std::stop_token = {}) const override;
};
// Read-only graph view; unknown sharing/locality is never synthesized.
class ResourceGraphQuery {
    std::shared_ptr<const Snapshot> snapshot_;
public:
    explicit ResourceGraphQuery(std::shared_ptr<const Snapshot> snapshot) : snapshot_(std::move(snapshot)) {}
    Json inspect(const std::string &id) const;
    Json cache_sharers(const std::string &logical_processor) const;
    Json accessible_memory(const std::string &resource) const;
    Json backends() const;
    Json environment_limits() const;
};
Json resource_hypotheses(const Snapshot &, const Json &code_evidence);
std::string export_dot(const Snapshot &);
std::string export_svg(const Snapshot &);
std::string export_html(const Snapshot &);
Json view_adapter(const Snapshot &);
Json platform_counters();

struct CliOptions {
    std::string command, fixture_name, snapshot_path, node_id, format = "dot", query = "node", left_path, right_path;
    SamplingOptions sampling;
    CharacterizationOptions characterization;
};
void register_commands(CLI::App &, CliOptions &);
int execute_cli(const CliOptions &, bool json = true, bool quiet = false);
int main_cli(int argc, char **argv);
} // namespace hardware_palace
