#include "hardware_palace/palace.hpp"
#include <openssl/evp.h>
#include <algorithm>
#include <bit>
#include <chrono>
#include <cmath>
#include <ctime>
#include <fstream>
#include <filesystem>
#include <functional>
#include <iomanip>
#include <limits>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <stdexcept>

namespace hardware_palace {
namespace {
const std::vector<std::string> kinds = {"host", "socket", "physical_core", "logical_processor", "cache", "numa_node", "ram_pool", "gpu_device", "gpu_memory_pool", "storage_device", "interconnect", "process", "execution_environment"};
const std::vector<std::string> relations = {"contains", "shares_cache", "attached_to", "local_to", "reachable_via", "schedules_on", "allocates_from"};
const std::set<std::string> units = {"bytes", "Hz", "seconds", "bytes/s", "operations/s", "percent", "count"};
const std::regex time_pattern("[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\\.[0-9]{1,9})?Z");
void require(bool condition, const char *reason) { if (!condition) throw std::invalid_argument(reason); }
void exact_keys(const Json &j, const std::set<std::string> &keys) {
    require(j.is_object(), "EXPECTED_OBJECT");
    require(j.size() == keys.size(), "INVALID_CONTRACT_KEYS");
    for (const auto &[key, _] : j.items()) require(keys.contains(key), "INVALID_CONTRACT_KEYS");
}
void observation(const Json &j) {
    exact_keys(j, {"value", "unit", "status", "reason", "source", "observed_at", "scope"});
    require(j["unit"].is_null() || (j["unit"].is_string() && units.contains(j["unit"].get<std::string>())), "INVALID_UNIT");
    require(j["source"].is_string() && !j["source"].get<std::string>().empty() && j["scope"].is_string(), "MISSING_PROVENANCE");
    require(j["observed_at"].is_string() && std::regex_match(j["observed_at"].get<std::string>(), time_pattern), "MISSING_OR_INVALID_TIMESTAMP");
    require(j["status"].is_string(), "INVALID_OBSERVATION_STATUS");
    const auto status = j["status"].get<std::string>();
    require(status == "reported" || status == "measured" || status == "synthetic" || status == "unavailable", "INVALID_OBSERVATION_STATUS");
    if (j["value"].is_null()) require(status == "unavailable" && j["reason"].is_string() && !j["reason"].get<std::string>().empty(), "UNKNOWN_REQUIRES_REASON");
    else require(status != "unavailable" && j["reason"].is_null(), "KNOWN_VALUE_CONTRADICTION");
    if (!j["unit"].is_null() && !j["value"].is_null()) {
        require(j["value"].is_number(), "QUANTITY_MUST_BE_NUMERIC");
        require(std::isfinite(j["value"].get<double>()) && j["value"].get<double>() >= 0, "NEGATIVE_OR_NONFINITE_QUANTITY");
        if (j["unit"] == "bytes" || j["unit"] == "count") require(j["value"].is_number_integer(), "INTEGER_QUANTITY_REQUIRED");
        if (j["unit"] == "percent") require(j["value"].get<double>() <= 100, "INVALID_PERCENT");
    }
}
void strip_times(Json &j) {
    if (j.is_object()) { j.erase("observed_at"); for (auto &v : j) strip_times(v); }
    else if (j.is_array()) for (auto &v : j) strip_times(v);
}
Json canonical_value(const Json &value) {
    if (value.is_object()) { Json object = Json::object(); for (const auto &[key, child] : value.items()) object[key] = canonical_value(child); return Json::array({"object", object}); }
    if (value.is_array()) { Json array = Json::array(); for (const auto &child : value) array.push_back(canonical_value(child)); return Json::array({"array", array}); }
    if (value.is_string()) return Json::array({"string", value});
    if (value.is_boolean()) return Json::array({"boolean", value});
    if (value.is_null()) return Json::array({"null"});
    if (value.is_number_float()) { std::ostringstream hex; hex << std::hex << std::setw(16) << std::setfill('0') << std::bit_cast<std::uint64_t>(value.get<double>()); return Json::array({"float64", hex.str()}); }
    return Json::array({"integer", value.dump()});
}
void stamp_times(Json &j, const Json &time) {
    if (j.is_object()) { if (j.contains("observed_at")) j["observed_at"] = time; for (auto &child : j) stamp_times(child, time); }
    else if (j.is_array()) for (auto &child : j) stamp_times(child, time);
}
std::string digest(const std::string &data) {
    unsigned char hash[EVP_MAX_MD_SIZE]; unsigned length = 0;
    if (!EVP_Digest(data.data(), data.size(), hash, &length, EVP_sha256(), nullptr)) throw std::runtime_error("HASH_UNAVAILABLE");
    std::ostringstream out; for (unsigned i = 0; i < length; ++i) out << std::hex << std::setw(2) << std::setfill('0') << unsigned(hash[i]);
    return out.str();
}
void sort_inventory(Json &j) {
    for (auto key : {"nodes", "edges"}) if (j.contains(key)) std::sort(j[key].begin(), j[key].end(), [](const Json &a, const Json &b) { return a.at("id").get<std::string>() < b.at("id").get<std::string>(); });
    if (j.contains("coverage_warnings")) { auto &w = j["coverage_warnings"]; std::sort(w.begin(), w.end()); w.erase(std::unique(w.begin(), w.end()), w.end()); }
}
}
std::string name(ResourceKind kind) { return kinds.at(static_cast<std::size_t>(kind)); }
std::string name(Relation relation) { return relations.at(static_cast<std::size_t>(relation)); }
std::string timestamp() {
    const auto now = std::chrono::system_clock::now();
    const auto time = std::chrono::system_clock::to_time_t(now);
    std::tm tm{};
#ifdef _WIN32
    gmtime_s(&tm, &time);
#else
    gmtime_r(&time, &tm);
#endif
    std::ostringstream out; out << std::put_time(&tm, "%Y-%m-%dT%H:%M:%S") << '.' << std::setw(6) << std::setfill('0') << (std::chrono::duration_cast<std::chrono::microseconds>(now.time_since_epoch()).count() % 1000000) << 'Z';
    return out.str();
}
Json observed(Json value, std::string unit, std::string source, std::string scope, std::string status) {
    return {{"value", value}, {"unit", unit.empty() ? Json(nullptr) : Json(unit)}, {"status", status}, {"reason", nullptr}, {"source", source}, {"observed_at", "pending"}, {"scope", scope}};
}
Json unavailable(std::string reason, std::string unit, std::string source, std::string scope) {
    auto j = observed(nullptr, unit, source, scope, "unavailable"); j["reason"] = reason; return j;
}
std::uint64_t convert_bytes(std::uint64_t value, const std::string &unit) {
    const std::map<std::string, std::uint64_t> factors = {{"bytes", 1}, {"KiB", 1024}, {"MiB", 1024*1024}, {"GiB", 1024ULL*1024*1024}};
    const auto found = factors.find(unit); require(found != factors.end(), "INVALID_BYTE_UNIT");
    require(value <= std::numeric_limits<std::uint64_t>::max()/found->second, "QUANTITY_OVERFLOW"); return value*found->second;
}
double convert_quantity(double value, const std::string &from, const std::string &to) {
    const std::map<std::string, std::pair<std::string, double>> table = {{"Hz", {"frequency", 1}}, {"kHz", {"frequency", 1e3}}, {"MHz", {"frequency", 1e6}}, {"GHz", {"frequency", 1e9}}, {"seconds", {"time", 1}}, {"ms", {"time", 1e-3}}, {"us", {"time", 1e-6}}, {"ns", {"time", 1e-9}}};
    require(table.contains(from) && table.contains(to) && table.at(from).first == table.at(to).first, "INCOMPATIBLE_UNITS");
    require(std::isfinite(value) && value >= 0, "INVALID_QUANTITY");
    const double result = value*table.at(from).second/table.at(to).second; require(std::isfinite(result), "QUANTITY_OVERFLOW"); return result;
}
void validate(const Json &j) {
    exact_keys(j, {"schema_version", "snapshot_id", "inventory_hash", "os", "collected_at", "collector_version", "environment_type", "synthetic", "nodes", "edges", "coverage_warnings", "telemetry"});
    require(j["schema_version"] == schema_version && j["collector_version"].is_string(), "UNSUPPORTED_SCHEMA_VERSION");
    for (auto key : {"snapshot_id", "inventory_hash", "os", "collected_at", "environment_type"}) require(j[key].is_string() && !j[key].get<std::string>().empty(), "MISSING_METADATA");
    require(std::regex_match(j["collected_at"].get<std::string>(), time_pattern), "INVALID_COLLECTION_TIME");
    require(std::set<std::string>{"unknown", "native_process", "virtual_machine", "container", "restricted", "synthetic"}.contains(j["environment_type"].get<std::string>()), "INVALID_ENVIRONMENT_TYPE");
    require(j["synthetic"].is_boolean() && j["nodes"].is_array() && j["edges"].is_array() && j["telemetry"].is_array() && j["coverage_warnings"].is_array(), "INVALID_COLLECTIONS");
    require(j["nodes"].size() <= 4096 && j["edges"].size() <= 32768, "GRAPH_TOO_LARGE");
    const std::regex id_pattern("[a-zA-Z0-9_.:-]{1,128}");
    require(j["telemetry"].size() <= 512, "TOO_MANY_TELEMETRY_SAMPLES");
    std::set<std::string> ids, edge_ids; std::map<std::string, std::string> node_kinds; std::map<std::string, std::vector<std::string>> containment;
    for (const auto &node : j["nodes"]) {
        exact_keys(node, {"id", "kind", "label", "attributes", "availability", "source", "observed_at"});
        require(node["id"].is_string() && std::regex_match(node["id"].get<std::string>(), id_pattern), "INVALID_NODE_ID");
        require(ids.insert(node["id"].get<std::string>()).second, "DUPLICATE_NODE_ID");
        require(node["kind"].is_string() && std::find(kinds.begin(), kinds.end(), node["kind"].get<std::string>()) != kinds.end(), "INVALID_RESOURCE_KIND");
        node_kinds[node["id"].get<std::string>()] = node["kind"].get<std::string>();
        require(node["label"].is_string() && node["source"].is_string() && node["observed_at"].is_string() && node["attributes"].is_object(), "INVALID_NODE_FIELDS");
        require(!node["label"].get<std::string>().empty() && !node["source"].get<std::string>().empty() && std::regex_match(node["observed_at"].get<std::string>(), time_pattern), "INVALID_NODE_PROVENANCE");
        require(node["availability"] == "available" || node["availability"] == "partial" || node["availability"] == "unavailable", "INVALID_AVAILABILITY");
        for (const auto &[key, value] : node["attributes"].items()) {
            require(key != "serial_number" && key != "username" && key != "mac_address" && key != "credentials" && key != "password" && key != "api_key", "PRIVATE_FIELD_REFUSED");
            observation(value);
            if (j["synthetic"].get<bool>() && !value["value"].is_null()) require(value["status"] == "synthetic", "FIXTURE_CANNOT_CLAIM_REPORTED_OR_MEASURED_VALUES");
        }
    }
    for (const auto &edge : j["edges"]) {
        exact_keys(edge, {"id", "source", "destination", "relation", "capacity", "capacity_reason", "latency", "latency_reason", "evidence"});
        require(edge["id"].is_string() && std::regex_match(edge["id"].get<std::string>(), id_pattern) && edge_ids.insert(edge["id"].get<std::string>()).second, "DUPLICATE_OR_INVALID_EDGE_ID");
        require(edge["source"].is_string() && edge["destination"].is_string() && ids.contains(edge["source"].get<std::string>()) && ids.contains(edge["destination"].get<std::string>()), "DANGLING_EDGE");
        require(edge["relation"].is_string() && std::find(relations.begin(), relations.end(), edge["relation"].get<std::string>()) != relations.end(), "INVALID_RELATION");
        if (edge["relation"] == "shares_cache") require(node_kinds[edge["source"].get<std::string>()] == "logical_processor" && node_kinds[edge["destination"].get<std::string>()] == "cache", "INVALID_CACHE_RELATION");
        if (edge["relation"] == "allocates_from") require(node_kinds[edge["destination"].get<std::string>()] == "ram_pool" || node_kinds[edge["destination"].get<std::string>()] == "gpu_memory_pool", "INVALID_MEMORY_RELATION");
        if (edge["relation"] == "schedules_on") require(node_kinds[edge["destination"].get<std::string>()] == "logical_processor", "INVALID_SCHEDULING_RELATION");
        require(edge["evidence"].is_array() && !edge["evidence"].empty(), "MISSING_EDGE_EVIDENCE");
        for (const auto &e : edge["evidence"]) require(e.is_string(), "INVALID_EVIDENCE");
        for (const auto *key : {"capacity", "latency"}) {
            const auto reason_key = std::string(key) + "_reason";
            if (edge[key].is_null()) require(edge[reason_key].is_string() && !edge[reason_key].get<std::string>().empty(), "UNKNOWN_EDGE_QUANTITY_REQUIRES_REASON");
            else { observation(edge[key]); require(edge[reason_key].is_null(), "KNOWN_EDGE_QUANTITY_CONTRADICTION"); require(edge[key]["unit"] == (std::string(key) == "latency" ? "seconds" : "bytes/s"), "INVALID_EDGE_UNIT"); }
        }
        if (edge["relation"] == "contains") containment[edge["source"].get<std::string>()].push_back(edge["destination"].get<std::string>());
    }
    std::map<std::string, int> state;
    std::function<void(const std::string &)> visit = [&](const std::string &id) { require(state[id] != 1, "CONTAINMENT_CYCLE"); if (state[id] == 2) return; state[id] = 1; for (const auto &next : containment[id]) visit(next); state[id] = 2; };
    for (const auto &id : ids) visit(id);
    for (const auto &warning : j["coverage_warnings"]) require(warning.is_string(), "INVALID_WARNING");
    for (const auto &sample : j["telemetry"]) {
        exact_keys(sample, {"observed_at", "metrics"});
        require(sample["observed_at"].is_string() && std::regex_match(sample["observed_at"].get<std::string>(), time_pattern) && sample["metrics"].is_object(), "INVALID_TELEMETRY_SAMPLE");
        for (const auto &metric : sample["metrics"]) { observation(metric); if (j["synthetic"].get<bool>()) require(metric["status"] != "measured", "FIXTURE_MEASUREMENT_REFUSED"); }
    }
}
std::string canonical_inventory(const Json &snapshot) {
    Json inventory = snapshot;
    for (const auto *key : {"collected_at", "snapshot_id", "inventory_hash", "telemetry"}) inventory.erase(key);
    strip_times(inventory); sort_inventory(inventory); return canonical_value(inventory).dump();
}
std::string inventory_hash(const Json &snapshot) { return digest(canonical_inventory(snapshot)); }
Snapshot::Snapshot(Json data) : data_(std::move(data)) {
    validate(data_); if (data_["inventory_hash"] != hardware_palace::inventory_hash(data_)) throw std::invalid_argument("INVENTORY_HASH_MISMATCH");
    if (data_["snapshot_id"] != "snapshot-"+digest(data_["inventory_hash"].get<std::string>()+data_["collected_at"].get<std::string>()).substr(0, 24)) throw std::invalid_argument("SNAPSHOT_ID_MISMATCH");
    sort_inventory(data_);
}
Snapshot construct_graph(const Discovery &discovery) {
    Json result = {{"schema_version", schema_version}, {"collector_version", collector_version}, {"snapshot_id", "pending"}, {"inventory_hash", "pending"}, {"os", discovery.os}, {"environment_type", discovery.environment_type}, {"synthetic", discovery.synthetic}, {"collected_at", discovery.collected_at.empty() ? timestamp() : discovery.collected_at}, {"nodes", Json::array()}, {"edges", Json::array()}, {"coverage_warnings", discovery.warnings}, {"telemetry", Json::array()}};
    for (const auto &fact : discovery.resources) {
        auto attrs = fact.attributes; bool missing = false, known = false;
        stamp_times(attrs, result["collected_at"]);
        for (auto &field : attrs) { if (field["value"].is_null()) missing = true; else { known = true; if (discovery.synthetic) field["status"] = "synthetic"; } }
        result["nodes"].push_back({{"id", fact.id}, {"kind", name(fact.kind)}, {"label", fact.label}, {"attributes", attrs}, {"availability", !known && missing ? "unavailable" : missing ? "partial" : "available"}, {"source", fact.source}, {"observed_at", result["collected_at"]}});
    }
    std::size_t i = 0;
    auto links = discovery.relations;
    std::sort(links.begin(), links.end(), [](const auto &a, const auto &b) { return std::make_tuple(a.source, name(a.relation), a.destination, a.evidence, a.capacity.dump(), a.latency.dump()) < std::make_tuple(b.source, name(b.relation), b.destination, b.evidence, b.capacity.dump(), b.latency.dump()); });
    for (const auto &link : links) {
        auto capacity = link.capacity, latency = link.latency;
        for (auto *quantity : {&capacity, &latency}) if (!quantity->is_null()) { (*quantity)["observed_at"] = result["collected_at"]; if (discovery.synthetic && !(*quantity)["value"].is_null()) (*quantity)["status"] = "synthetic"; }
        result["edges"].push_back({{"id", "edge."+std::to_string(i++)}, {"source", link.source}, {"destination", link.destination}, {"relation", name(link.relation)}, {"capacity", capacity}, {"capacity_reason", capacity.is_null() ? Json("NOT_REPORTED") : Json(nullptr)}, {"latency", latency}, {"latency_reason", latency.is_null() ? Json("NOT_MEASURED") : Json(nullptr)}, {"evidence", link.evidence}});
    }
    sort_inventory(result); result["inventory_hash"] = inventory_hash(result); result["snapshot_id"] = "snapshot-"+digest(result["inventory_hash"].get<std::string>()+result["collected_at"].get<std::string>()).substr(0, 24);
    return Snapshot(std::move(result));
}
Snapshot load_snapshot(const std::string &path) {
    const std::filesystem::path file(path);
    for (const auto &name : {file.filename().string(), std::filesystem::weakly_canonical(file).filename().string()}) if (name == ".env" || name.starts_with(".env.")) throw std::invalid_argument("ENVIRONMENT_FILE_REFUSED");
    if (!std::filesystem::is_regular_file(file)) throw std::invalid_argument("SNAPSHOT_NOT_REGULAR_FILE");
    std::ifstream in(path, std::ios::binary); if (!in) throw std::runtime_error("SNAPSHOT_IO_ERROR");
    std::string data; char buffer[4096]; while (in.read(buffer, sizeof(buffer)) || in.gcount()) { data.append(buffer, static_cast<std::size_t>(in.gcount())); if (data.size() > 8*1024*1024) throw std::invalid_argument("SNAPSHOT_TOO_LARGE"); }
    std::vector<std::set<std::string>> keys;
    auto duplicate_check = [&](int, Json::parse_event_t event, Json &parsed) { if (event == Json::parse_event_t::object_start) keys.emplace_back(); else if (event == Json::parse_event_t::object_end) keys.pop_back(); else if (event == Json::parse_event_t::key && !keys.back().insert(parsed.get<std::string>()).second) throw std::invalid_argument("DUPLICATE_JSON_KEY"); return true; };
    return Snapshot(Json::parse(data, duplicate_check));
}
std::shared_ptr<const Snapshot> NativeSnapshotProvider::snapshot() const { return std::make_shared<const Snapshot>(construct_graph(discover())); }
Json ResourceGraphQuery::inspect(const std::string &id) const {
    for (const auto &node : snapshot_->json()["nodes"]) if (node["id"] == id) return node;
    throw std::invalid_argument("NODE_NOT_FOUND");
}
Json ResourceGraphQuery::cache_sharers(const std::string &id) const {
    if (inspect(id)["kind"] != "logical_processor") throw std::invalid_argument("LOGICAL_PROCESSOR_REQUIRED");
    std::set<std::string> cache_ids;
    for (const auto &e : snapshot_->json()["edges"]) if (e["source"] == id && e["relation"] == "shares_cache") cache_ids.insert(e["destination"]);
    if (cache_ids.empty()) return {{"value", nullptr}, {"reason", "CACHE_SHARING_NOT_EXPOSED"}};
    Json groups = Json::array();
    for (const auto &cache : cache_ids) { std::set<std::string> members; for (const auto &e : snapshot_->json()["edges"]) if (e["destination"] == cache && e["relation"] == "shares_cache") members.insert(e["source"]); groups.push_back({{"cache_id", cache}, {"logical_processors", members}}); }
    return {{"value", groups}, {"reason", nullptr}};
}
Json ResourceGraphQuery::accessible_memory(const std::string &id) const {
    inspect(id); std::set<std::string> seen{id}, pools; std::vector<std::string> pending{id};
    while (!pending.empty()) { auto current = pending.back(); pending.pop_back(); for (const auto &e : snapshot_->json()["edges"]) if (e["source"] == current && (e["relation"] == "allocates_from" || e["relation"] == "reachable_via" || e["relation"] == "local_to")) { auto next = e["destination"].get<std::string>(); if (seen.insert(next).second) pending.push_back(next); } }
    Json values = Json::array(); for (const auto &node : snapshot_->json()["nodes"]) if (seen.contains(node["id"].get<std::string>()) && (node["kind"] == "ram_pool" || node["kind"] == "gpu_memory_pool")) values.push_back(node);
    return {{"value", values.empty() ? Json(nullptr) : values}, {"reason", values.empty() ? Json("ACCESS_PATH_NOT_EXPOSED") : Json(nullptr)}, {"scope", "reported allocation/access relationships; not physical wiring or guaranteed allocation size"}};
}
Json ResourceGraphQuery::backends() const {
    Json values = Json::array(); for (const auto &node : snapshot_->json()["nodes"]) if (node["attributes"].contains("compute_backend")) values.push_back({{"resource", node["id"]}, {"backend", node["attributes"]["compute_backend"]}}); return values;
}
Json ResourceGraphQuery::environment_limits() const {
    Json values = Json::array(); for (const auto &node : snapshot_->json()["nodes"]) if (node["kind"] == "execution_environment") values.push_back(node); return values;
}
Json compare(const Snapshot &a, const Snapshot &b) {
    Json changes = Json::array(); std::map<std::string, Json> left, right;
    for (auto n : a.json()["nodes"]) { strip_times(n); left[n["id"]] = n; }
    for (auto n : b.json()["nodes"]) { strip_times(n); right[n["id"]] = n; }
    std::set<std::string> ids; for (const auto &[id, _] : left) ids.insert(id); for (const auto &[id, _] : right) ids.insert(id);
    for (const auto &id : ids) if (!left.contains(id) || !right.contains(id) || left[id] != right[id]) changes.push_back({{"node_id", id}, {"before", left.contains(id) ? left[id] : Json(nullptr)}, {"after", right.contains(id) ? right[id] : Json(nullptr)}});
    Json edge_changes = Json::array(); std::map<std::string, Json> before_edges, after_edges;
    for (auto edge : a.json()["edges"]) { strip_times(edge); before_edges[edge["id"]] = edge; }
    for (auto edge : b.json()["edges"]) { strip_times(edge); after_edges[edge["id"]] = edge; }
    std::set<std::string> edge_ids; for (const auto &[id, _] : before_edges) edge_ids.insert(id); for (const auto &[id, _] : after_edges) edge_ids.insert(id);
    for (const auto &id : edge_ids) if (!before_edges.contains(id) || !after_edges.contains(id) || before_edges[id] != after_edges[id]) edge_changes.push_back({{"edge_id", id}, {"before", before_edges.contains(id) ? before_edges[id] : Json(nullptr)}, {"after", after_edges.contains(id) ? after_edges[id] : Json(nullptr)}});
    return {{"schema_version", schema_version}, {"left_snapshot", a.id()}, {"right_snapshot", b.id()}, {"same_inventory", a.inventory_hash() == b.inventory_hash()}, {"node_changes", changes}, {"edge_changes", edge_changes}, {"environment_before", {{"os", a.json()["os"]}, {"type", a.json()["environment_type"]}, {"synthetic", a.json()["synthetic"]}}}, {"environment_after", {{"os", b.json()["os"]}, {"type", b.json()["environment_type"]}, {"synthetic", b.json()["synthetic"]}}}, {"limitations", {"Snapshot-local ordinal IDs are not physical device identity across machines.", "Different environments and fixtures are not hardware performance comparisons."}}};
}
Json resource_hypotheses(const Snapshot &snapshot, const Json &code_evidence) {
    Json hypotheses = Json::array();
    auto add = [&](const char *kind, const char *assumption) { hypotheses.push_back({{"kind", kind}, {"status", "hypothesis_only"}, {"evidence", code_evidence}, {"snapshot_id", snapshot.id()}, {"assumptions", {assumption}}, {"bottleneck_established", false}}); };
    if (code_evidence.value("repeated_allocations", false)) add("possible_allocation_pressure", "Static allocation candidates do not establish allocation frequency, peak live size or allocator cost.");
    if (code_evidence.value("working_set_bytes", Json(nullptr)).is_number_unsigned()) add("possible_cache_pressure", "Working-set estimate, actual cache membership and measured reuse/miss behavior must be checked; capacity alone is insufficient.");
    if (code_evidence.value("gpu_transfer", false)) add("possible_transfer_overhead", "No transfer cost or bottleneck is established without relevant device/path measurements.");
    add("compute_vs_memory_sensitivity_unknown", "No relevant per-program measurements were supplied. Big-O is unchanged; no runtime prediction or roofline is emitted.");
    return hypotheses;
}
} // namespace hardware_palace
