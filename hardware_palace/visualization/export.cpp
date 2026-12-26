#include "hardware_palace/palace.hpp"
#include <algorithm>
#include <iomanip>
#include <map>
#include <sstream>

namespace hardware_palace {
namespace {
std::string escape(const std::string &value, bool xml) {
    std::string out;
    for (char c : value) { if (xml) { if (static_cast<unsigned char>(c) < 32 && c != '\n' && c != '\r' && c != '\t') out += '?'; else if (c == '&') out += "&amp;"; else if (c == '<') out += "&lt;"; else if (c == '>') out += "&gt;"; else if (c == '"') out += "&quot;"; else if (c == '\'') out += "&#39;"; else out += c; }
        else { if (c == '"' || c == '\\') { out += '\\'; out += c; } else if (c == '\n' || c == '\r') out += "\\n"; else out += c; } }
    return out;
}
std::string short_text(const std::string &s, std::size_t max = 34) { if (s.size() <= max) return s; auto end = max-3; while (end > 0 && (static_cast<unsigned char>(s[end]) & 0xc0) == 0x80) --end; return s.substr(0, end)+"..."; }
std::string capacity(const Json &node) {
    for (const auto *key : {"capacity", "memory_limit_bytes", "reported_frequency"}) if (node["attributes"].contains(key)) { const auto &quantity = node["attributes"][key]; if (quantity["value"].is_null()) return std::string(key)+": unknown ("+quantity["reason"].get<std::string>()+")"; return std::string(key)+": "+quantity["value"].dump()+" "+quantity["unit"].get<std::string>(); }
    return "availability: "+node["availability"].get<std::string>();
}
std::string unknown_fields(const Json &node) {
    std::string text;
    for (const auto &[key, value] : node["attributes"].items()) if (value["value"].is_null()) { if (!text.empty()) text += ", "; text += key; }
    return text.empty() ? "availability: "+node["availability"].get<std::string>() : "unknown: "+text;
}
}
Json view_adapter(const Snapshot &snapshot) {
    const std::map<std::string, int> columns = {{"host", 0}, {"socket", 1}, {"physical_core", 2}, {"logical_processor", 3}, {"cache", 4}, {"numa_node", 5}, {"ram_pool", 6}, {"gpu_device", 7}, {"gpu_memory_pool", 8}, {"storage_device", 7}, {"interconnect", 8}, {"execution_environment", 1}, {"process", 2}};
    std::map<int, int> rows; Json positions = Json::object(); int max_row = 0;
    for (const auto &node : snapshot.json()["nodes"]) { auto column = columns.at(node["kind"].get<std::string>()); const auto row = rows[column]++; max_row = std::max(max_row, row); positions[node["id"].get<std::string>()] = {{"x", 24+column*280}, {"y", 150+row*164}, {"width", 250}, {"height", 136}}; }
    return {{"schema_version", schema_version}, {"snapshot_id", snapshot.id()}, {"read_only", true}, {"synthetic", snapshot.json()["synthetic"]}, {"width", 2540}, {"height", 300+max_row*164}, {"positions", positions}, {"inventory_layer", {{"nodes", snapshot.json()["nodes"]}, {"edges", snapshot.json()["edges"]}}}, {"telemetry_layer", snapshot.json()["telemetry"]}, {"coverage_warnings", snapshot.json()["coverage_warnings"]}};
}
std::string export_dot(const Snapshot &snapshot) {
    std::ostringstream out; out << "digraph hardware_palace {\n  rankdir=LR;\n  graph [label=\"" << (snapshot.json()["synthetic"].get<bool>() ? "SYNTHETIC: NOT A MACHINE MEASUREMENT" : "VISIBLE TOPOLOGY; UNKNOWN RELATIONSHIPS OMITTED") << "\", labelloc=t];\n";
    for (const auto &node : snapshot.json()["nodes"]) { auto label = node["label"].get<std::string>()+"\n"+node["id"].get<std::string>()+"\n"+capacity(node)+"\nsource: "+node["source"].get<std::string>(); out << "  \"" << escape(node["id"], false) << "\" [shape=box,label=\"" << escape(label, false) << "\"];\n"; }
    for (const auto &edge : snapshot.json()["edges"]) out << "  \"" << escape(edge["source"], false) << "\" -> \"" << escape(edge["destination"], false) << "\" [label=\"" << escape(edge["relation"], false) << "\"];\n";
    out << "}\n"; return out.str();
}
std::string export_svg(const Snapshot &snapshot) {
    const auto view = view_adapter(snapshot); const auto &positions = view["positions"];
    std::ostringstream out;
    out << "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"" << view["width"] << "\" height=\"" << view["height"] << "\" viewBox=\"0 0 " << view["width"] << ' ' << view["height"] << "\" role=\"img\" aria-label=\"Hardware resource topology\">\n";
    out << "<rect width=\"100%\" height=\"100%\" fill=\"#101a24\"/><g font-family=\"monospace\" fill=\"#e4eef4\"><text x=\"24\" y=\"32\" font-size=\"22\">Hardware memory palace</text>";
    out << "<text x=\"24\" y=\"60\" font-size=\"14\">" << (snapshot.json()["synthetic"].get<bool>() ? "SYNTHETIC FIXTURE — NOT A MACHINE MEASUREMENT" : "Visible resources only; physical host relationships may be unknown") << "</text><text x=\"24\" y=\"85\" font-size=\"12\">" << escape(snapshot.id()+" | OS: "+snapshot.json()["os"].get<std::string>()+" | environment: "+snapshot.json()["environment_type"].get<std::string>(), true) << "</text>";
    for (const auto &edge : snapshot.json()["edges"]) {
        const auto &a = positions[edge["source"].get<std::string>()], &b = positions[edge["destination"].get<std::string>()];
        auto x1 = a["x"].get<int>()+250, y1 = a["y"].get<int>()+68, x2 = b["x"].get<int>(), y2 = b["y"].get<int>()+68;
        out << "<path d=\"M " << x1 << ' ' << y1 << " C " << x1+20 << ' ' << y1 << ',' << x2-20 << ' ' << y2 << ',' << x2 << ' ' << y2 << "\" fill=\"none\" stroke=\"" << (edge["relation"] == "contains" ? "#3f566b" : "#64b7a3") << "\" stroke-width=\"1\"><title>" << escape(edge["source"].get<std::string>()+" "+edge["relation"].get<std::string>()+" "+edge["destination"].get<std::string>()+"\n"+edge["evidence"].dump(), true) << "</title></path>";
    }
    for (const auto &node : snapshot.json()["nodes"]) {
        const auto &p = positions[node["id"].get<std::string>()]; const int x = p["x"], y = p["y"];
        out << "<g data-resource-id=\"" << escape(node["id"], true) << "\"><title>" << escape(node.dump(2), true) << "</title><rect x=\"" << x << "\" y=\"" << y << "\" width=\"250\" height=\"136\" rx=\"8\" fill=\"#1b2a39\" stroke=\"#78958d\"/>";
        std::vector<std::string> lines = {node["id"], short_text(node["label"], 33), short_text(capacity(node), 35), short_text(unknown_fields(node), 35), short_text("source: "+node["source"].get<std::string>(), 35)};
        int offset = 21; for (const auto &line : lines) { out << "<text x=\"" << x+10 << "\" y=\"" << y+offset << "\" font-size=\"11\">" << escape(line, true) << "</text>"; offset += 24; }
        out << "</g>";
    }
    out << "</g></svg>\n"; return out.str();
}
std::string export_html(const Snapshot &snapshot) {
    std::ostringstream out;
    out << "<!doctype html><html lang=\"en\"><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"><meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-palace-local-controls'\"><title>Hardware memory palace</title><style>body{margin:0;background:#101a24;color:#e4eef4;font:15px system-ui}header,details{padding:16px}button{margin-right:8px;padding:8px}#viewport{overflow:auto;height:76vh;border-block:1px solid #78958d}svg{display:block}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><header><strong>Hardware memory palace</strong> <button id=\"in\">Zoom in</button><button id=\"out\">Zoom out</button><button id=\"reset\">Reset</button><span>Scroll to pan; hover nodes/edges for sources and unavailable reasons.</span></header><div id=\"viewport\">";
    out << export_svg(snapshot) << "</div><details open><summary>Coverage and unknown topology</summary><pre>" << escape(snapshot.json()["coverage_warnings"].dump(2), true) << "</pre></details><details><summary>Separate telemetry layer (empty unless explicitly attached)</summary><pre>" << escape(snapshot.json()["telemetry"].dump(2), true) << "</pre></details><script nonce=\"palace-local-controls\">const svg=document.querySelector('svg');const w=Number(svg.getAttribute('width')),h=Number(svg.getAttribute('height'));let scale=1;function zoom(f){scale=Math.min(3,Math.max(.2,scale*f));svg.setAttribute('width',String(w*scale));svg.setAttribute('height',String(h*scale));}document.getElementById('in').onclick=()=>zoom(1.25);document.getElementById('out').onclick=()=>zoom(.8);document.getElementById('reset').onclick=()=>{scale=1;zoom(1);};</script></html>\n";
    return out.str();
}
} // namespace hardware_palace
