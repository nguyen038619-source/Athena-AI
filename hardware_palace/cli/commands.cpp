#include "hardware_palace/palace.hpp"
#include <csignal>
#include <iostream>
#include <stdexcept>
#include <thread>

namespace hardware_palace {
namespace {
// Only the single-threaded CLI signal guard uses this signal-safe flag.
volatile std::sig_atomic_t interrupted = 0;
extern "C" void cancellation_handler(int) { interrupted = 1; }
class Cancellation {
    using Handler = void (*)(int);
    Handler previous_;
    std::stop_source source_;
    std::jthread watcher_;
public:
    Cancellation() : previous_(std::signal(SIGINT, cancellation_handler)), watcher_([this](std::stop_token stop) { while (!stop.stop_requested()) { if (interrupted) { source_.request_stop(); return; } std::this_thread::sleep_for(std::chrono::milliseconds(5)); } }) { interrupted = 0; }
    ~Cancellation() { watcher_.request_stop(); watcher_.join(); std::signal(SIGINT, previous_); }
    std::stop_token token() const { return source_.get_token(); }
};
Snapshot get_snapshot(const CliOptions &options) {
    if (!options.snapshot_path.empty()) return load_snapshot(options.snapshot_path);
    return construct_graph(options.fixture_name.empty() ? discover() : fixture(options.fixture_name));
}
}
void register_commands(CLI::App &app, CliOptions &options) {
    app.require_subcommand(1, 1);
    auto command = [&](const std::string &name, const std::string &description, bool snapshot_input, bool fixtures) {
        auto *sub = app.add_subcommand(name, description); sub->fallthrough(); sub->callback([&options, name] { options.command = name; });
        CLI::Option *fixture_option = nullptr;
        if (fixtures) fixture_option = sub->add_option("--fixture", options.fixture_name, "Explicit synthetic scenario, never a machine measurement")->check(CLI::IsMember(fixture_names()));
        if (snapshot_input) { auto *snap = sub->add_option("--snapshot", options.snapshot_path, "Read a locally saved, validated inventory snapshot"); if (fixture_option) fixture_option->excludes(snap); }
        return sub;
    };
    command("scan", "Read-only visible hardware inventory (no telemetry or benchmarks)", false, true);
    auto *map = command("map", "Export a deterministic read-only topology", true, true);
    map->add_option("--format", options.format)->check(CLI::IsMember({"json", "dot", "svg", "html", "adapter"}));
    auto *inspect = command("inspect", "Inspect a node or query explicit graph relationships", true, true);
    inspect->add_option("node-id", options.node_id);
    inspect->add_option("--query", options.query)->check(CLI::IsMember({"node", "cache-sharers", "memory", "backends", "limits"}));
    auto *sample = command("sample", "Explicitly sample bounded read-only counters", false, true);
    sample->add_option("--duration-seconds", options.sampling.duration_seconds)->check(CLI::Range(0.02, 5.0));
    sample->add_option("--interval-seconds", options.sampling.interval_seconds)->check(CLI::Range(0.02, 5.0));
    auto *characterize = command("characterize", "Run bounded operator-owned native microbenchmarks", false, true);
    characterize->add_option("--budget-seconds", options.characterization.budget_seconds)->check(CLI::Range(0.03, 5.0));
    characterize->add_option("--max-bytes", options.characterization.max_bytes)->check(CLI::Range(4096ULL, 64ULL*1024*1024));
    characterize->add_option("--trials", options.characterization.trials)->check(CLI::Range(3, 9));
    characterize->add_option("--seed", options.characterization.seed);
    auto *comparison = command("compare", "Compare inventory facts without ranking hardware performance", false, false);
    comparison->add_option("snapshot-a", options.left_path)->required(); comparison->add_option("snapshot-b", options.right_path)->required();
}
int execute_cli(const CliOptions &options, bool json, bool quiet) {
    auto output = [&](const Json &data) { if (!quiet) std::cout << data.dump(json ? -1 : 2) << '\n'; };
    try {
        if (options.command == "compare") { output(compare(load_snapshot(options.left_path), load_snapshot(options.right_path))); return 0; }
        auto snapshot = get_snapshot(options);
        if (options.command == "scan") { output(snapshot.json()); return 0; }
        if (options.command == "map") {
            if (options.format == "json") output(snapshot.json());
            else if (options.format == "adapter") output(view_adapter(snapshot));
            else if (!quiet) std::cout << (options.format == "dot" ? export_dot(snapshot) : options.format == "svg" ? export_svg(snapshot) : export_html(snapshot));
            return 0;
        }
        if (options.command == "inspect") {
            ResourceGraphQuery graph(std::make_shared<const Snapshot>(snapshot));
            if (options.query == "backends") output(graph.backends());
            else if (options.query == "limits") output(graph.environment_limits());
            else { if (options.node_id.empty()) throw std::invalid_argument("NODE_ID_REQUIRED"); output(options.query == "node" ? graph.inspect(options.node_id) : options.query == "cache-sharers" ? graph.cache_sharers(options.node_id) : graph.accessible_memory(options.node_id)); }
            return 0;
        }
        if (options.command == "sample" || options.command == "characterize") {
            if (snapshot.json()["synthetic"].get<bool>()) {
                if (options.command == "characterize") { output({{"schema_version", schema_version}, {"snapshot_id", snapshot.id()}, {"synthetic", true}, {"status", "unsupported"}, {"reason", "SYNTHETIC_FIXTURE_HAS_NO_MACHINE_MEASUREMENTS"}}); return 4; }
                auto metric = options.fixture_name == "unavailable-counters" ? unavailable("COUNTERS_UNAVAILABLE_IN_FIXTURE", "percent", "fixture", "synthetic CPU") : observed(25, "percent", "fixture", "synthetic CPU; not a measurement", "synthetic"); metric["observed_at"] = snapshot.json()["collected_at"];
                output({{"schema_version", schema_version}, {"snapshot_id", snapshot.id()}, {"synthetic", true}, {"status", "completed"}, {"samples", Json::array({{{"observed_at", snapshot.json()["collected_at"]}, {"metrics", {{"cpu_utilization", metric}}}}})}}); return 0;
            }
            Cancellation cancellation;
            auto result = options.command == "sample" ? NativeTelemetryProvider().sample(options.sampling, cancellation.token()) : NativeCharacterizationProvider().characterize(options.characterization, cancellation.token());
            result["snapshot_id"] = snapshot.id(); result["inventory_hash"] = snapshot.inventory_hash(); result["synthetic"] = false;
            output(result); return result["status"] == "cancelled" ? 4 : 0;
        }
        throw std::invalid_argument("UNKNOWN_HARDWARE_COMMAND");
    } catch (const std::invalid_argument &error) {
        auto body = Json{{"schema_version", schema_version}, {"error", {{"code", error.what()}}}};
        if (json) std::cout << body.dump() << '\n'; else std::cerr << body.dump() << '\n'; return 2;
    } catch (const Json::exception &) {
        const Json body = {{"schema_version", schema_version}, {"error", {{"code", "INVALID_SNAPSHOT_JSON"}}}};
        if (json) std::cout << body.dump() << '\n'; else std::cerr << body.dump() << '\n'; return 2;
    } catch (const std::exception &) {
        const Json body = {{"schema_version", schema_version}, {"error", {{"code", "HARDWARE_COLLECTION_OR_IO_ERROR"}}}};
        if (json) std::cout << body.dump() << '\n'; else std::cerr << body.dump() << '\n'; return 3;
    }
}
int main_cli(int argc, char **argv) {
    CLI::App app{"Deterministic local hardware inventory; characterization is explicit", "athena-hardware"};
    bool json = false, quiet = false; app.add_flag("--json", json); app.add_flag("--quiet", quiet); app.set_version_flag("--version", collector_version);
    CliOptions options; register_commands(app, options);
    try { app.parse(argc, argv); }
    catch (const CLI::ParseError &e) {
        if (e.get_exit_code() == 0) return app.exit(e);
        bool requested_json = json; for (int i = 1; i < argc; ++i) if (std::string(argv[i]) == "--json") requested_json = true;
        if (requested_json) std::cout << Json({{"schema_version", schema_version}, {"error", {{"code", "INVALID_HARDWARE_ARGUMENTS"}}}}).dump() << '\n'; else app.exit(e);
        return 2;
    }
    return execute_cli(options, json, quiet);
}
} // namespace hardware_palace
