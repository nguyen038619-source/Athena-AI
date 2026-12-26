#include "hardware_palace/palace.hpp"
#include <algorithm>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <type_traits>

using namespace hardware_palace;
namespace {
int checks = 0;
void check(bool value, const char *message) { ++checks; if (!value) throw std::runtime_error(message); }
template<typename F> void rejects(F call, const char *message) { ++checks; try { call(); } catch (const std::exception &) { return; } throw std::runtime_error(message); }
Json &find(Json &j, const std::string &id) { for (auto &node : j["nodes"]) if (node["id"] == id) return node; throw std::runtime_error("fixture node missing"); }
}
int main() {
    try {
        static_assert(std::is_same_v<decltype(std::declval<const Snapshot &>().json()), const Json &>);
        check(convert_bytes(2, "MiB") == 2097152, "byte conversion");
        check(convert_quantity(1, "GHz", "Hz") == 1e9, "frequency conversion");
        check(convert_quantity(1, "ms", "seconds") == 0.001, "time conversion");
        rejects([] { convert_bytes(std::numeric_limits<std::uint64_t>::max(), "GiB"); }, "overflow accepted");
        rejects([] { convert_quantity(-1, "Hz", "MHz"); }, "negative conversion accepted");
        rejects([] { convert_quantity(1, "Hz", "seconds"); }, "incompatible units accepted");
        auto snapshot = construct_graph(fixture("single-socket-smt")); const auto original = snapshot.json();
        check(original["synthetic"] == true, "fixture not synthetic");
        check(snapshot.inventory_hash().size() == 64, "hash missing");
        auto different_time = original; different_time["collected_at"] = "2001-01-01T00:00:00Z"; different_time["telemetry"] = Json::array({{{"volatile", 123}}});
        for (auto &node : different_time["nodes"]) node["observed_at"] = "2001-01-01T00:00:00Z";
        check(inventory_hash(original) == inventory_hash(different_time), "volatile data changes inventory hash");
        auto reordered = original; std::reverse(reordered["nodes"].begin(), reordered["nodes"].end()); std::reverse(reordered["edges"].begin(), reordered["edges"].end());
        check(canonical_inventory(reordered) == canonical_inventory(original), "ordering changes canonical inventory");
        auto facts = fixture("single-socket-smt"); std::reverse(facts.resources.begin(), facts.resources.end()); std::reverse(facts.relations.begin(), facts.relations.end());
        check(construct_graph(facts).json().dump() == original.dump(), "graph construction not deterministic");
        auto bad = original; bad["nodes"].push_back(bad["nodes"][0]); rejects([&] { validate(bad); }, "duplicate node accepted");
        bad = original; bad["edges"][0]["destination"] = "missing"; rejects([&] { validate(bad); }, "dangling edge accepted");
        bad = original; bad["edges"].push_back(bad["edges"][0]); rejects([&] { validate(bad); }, "duplicate edge id accepted");
        bad = original; find(bad, "memory.ram.0")["attributes"]["capacity"]["value"] = -1; rejects([&] { validate(bad); }, "negative capacity accepted");
        bad = original; find(bad, "memory.ram.0")["attributes"]["capacity"]["unit"] = "bananas"; rejects([&] { validate(bad); }, "invalid unit accepted");
        bad = original; find(bad, "memory.ram.0")["attributes"]["capacity"]["value"] = 1.5; rejects([&] { validate(bad); }, "fractional bytes accepted");
        bad = original; find(bad, "memory.ram.0")["attributes"]["bandwidth"]["reason"] = nullptr; rejects([&] { validate(bad); }, "unknown without reason accepted");
        bad = original; find(bad, "host")["attributes"]["username"] = observed("fixture-only", "", "test"); rejects([&] { validate(bad); }, "private field accepted");
        auto cyclic = fixture("single-socket-smt"); cyclic.relations.push_back({"cpu.logical.0", "host", Relation::contains, {"invalid fixture cycle"}}); rejects([&] { construct_graph(cyclic); }, "containment cycle accepted");
        bad = original; find(bad, "memory.ram.0")["attributes"]["capacity"]["value"] = 999; rejects([&] { Snapshot s(bad); }, "hash mismatch accepted");
        ResourceGraphQuery query(std::make_shared<const Snapshot>(snapshot));
        check(query.cache_sharers("cpu.logical.0")["value"].size() == 2, "shared cache groups");
        std::size_t l2_nodes = 0, l2_edges = 0;
        for (const auto &node : original["nodes"]) if (node["id"] == "cache.l2.0") ++l2_nodes;
        for (const auto &edge : original["edges"]) if (edge["destination"] == "cache.l2.0" && edge["relation"] == "shares_cache") ++l2_edges;
        check(l2_nodes == 1 && l2_edges == 4, "shared cache duplicated");
        check(query.accessible_memory("process.self")["value"].size() == 1, "RAM query");
        check(query.backends().size() == 1, "backend query");
        check(query.environment_limits().size() == 1, "limits query");
        rejects([&] { query.inspect("absent"); }, "missing node accepted");
        check(compare(snapshot, snapshot)["same_inventory"] == true, "identity comparison");
        for (const auto &scenario : fixture_names()) {
            auto sample = construct_graph(fixture(scenario)); validate(sample.json());
            check(sample.json()["synthetic"] == true, "synthetic scenario missing marker");
            check(export_dot(sample).find("SYNTHETIC") != std::string::npos, "DOT synthetic warning missing");
            check(export_svg(sample).find("SYNTHETIC") != std::string::npos, "SVG synthetic warning missing");
            check(export_html(sample).find("Coverage and unknown topology") != std::string::npos, "HTML warnings missing");
            check(export_svg(sample) == export_svg(sample), "SVG not deterministic");
            check(view_adapter(sample)["read_only"] == true, "view is not read-only");
        }
        auto integrated = std::make_shared<const Snapshot>(construct_graph(fixture("integrated-gpu")));
        check(ResourceGraphQuery(integrated).accessible_memory("gpu.0")["value"][0]["id"] == "memory.ram.0", "unified memory not shared");
        for (const auto &node : integrated->json()["nodes"]) check(node["kind"] != "gpu_memory_pool", "unified RAM double-counted as VRAM");
        auto guest = std::make_shared<const Snapshot>(construct_graph(fixture("restricted-vm")));
        check(ResourceGraphQuery(guest).cache_sharers("cpu.logical.0")["value"].is_null(), "guest cache mapping invented");
        check(ResourceGraphQuery(guest).inspect("host")["attributes"]["physical_core_count"]["value"].is_null(), "guest physical topology invented");
        auto hypotheses = resource_hypotheses(snapshot, {{"repeated_allocations", true}, {"gpu_transfer", true}});
        for (const auto &h : hypotheses) check(h["bottleneck_established"] == false, "unmeasured bottleneck asserted");
        rejects([] { NativeTelemetryProvider().sample({10, .1}); }, "unbounded sample accepted");
        rejects([] { NativeCharacterizationProvider().characterize({10, 4096, 3, 42}); }, "unbounded characterization accepted");
        std::stop_source stop; stop.request_stop();
        check(NativeCharacterizationProvider().characterize({.03, 4096, 3, 42}, stop.get_token())["status"] == "cancelled", "characterization cancellation");
        check(NativeTelemetryProvider().sample({.02, .02}, stop.get_token())["samples"].empty(), "sampling cancellation");
        std::cout << checks << " hardware palace checks passed\n";
        return 0;
    } catch (const std::exception &error) { std::cerr << "Hardware test failure: " << error.what() << '\n'; return 1; }
}
