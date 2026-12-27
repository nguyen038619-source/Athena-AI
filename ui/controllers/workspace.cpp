#include "workspace.hpp"
#include "ui/assets.hpp"
#include <algorithm>
#include <cctype>
#include <chrono>
#include <cstdlib>
#include <ctime>
#include <fstream>
#include <regex>
#include <map>
#include <sstream>
#include <stdexcept>
#include <thread>
namespace athena {
namespace {
std::string rml_escape(const std::string &input) {
    std::string out;
    for (char c : input) {
        if (c == '&')
            out += "&amp;";
        else if (c == '<')
            out += "&lt;";
        else if (c == '>')
            out += "&gt;";
        else if (c == '\"')
            out += "&quot;";
        else if (c == '{')
            out += "&#123;";
        else if (c == '}')
            out += "&#125;";
        else
            out += c;
    }
    return out;
}
long long number(const std::string &v, long long fallback) {
    if (v.empty())
        return fallback;
    size_t end = 0;
    auto n = std::stoll(v, &end);
    if (end != v.size())
        throw ApiError(400, "INVALID_REQUEST", "Enter a whole number.");
    return n;
}
} // namespace
Workspace::Workspace(Rml::Context *context) : context_(context) {
    auto model = context_->CreateDataModel("shell");
    model.Bind("title", &title_);
    model.Bind("status", &status_);
    model_ = model.GetModelHandle();
    document = context_->LoadDocument(asset_directory + "/documents/shell.rml");
    if (!document)
        throw std::runtime_error("Cannot load shell.rml");
    document->AddEventListener("click", this);
    document->AddEventListener("change", this);
    document->Show();
    try {
        config_ = load_config();
    } catch (...) {
        notice("Invalid configuration. Set a valid local endpoint in Settings.");
    }
    navigate("overview");
    send("GET", "/health", Json::object(), "health");
}
Workspace::~Workspace() {
    clear_secret();
    if (document) {
        document->RemoveEventListener("click", this);
        document->RemoveEventListener("change", this);
        document->Close();
    }
}
void Workspace::text(const std::string &id, const std::string &content) {
    if (auto *e = document->GetElementById(id))
        e->SetInnerRML(rml_escape(content));
}
void Workspace::notice(const std::string &message) {
    text("notice", message);
}
std::string Workspace::value(const std::string &id) const {
    auto *control = dynamic_cast<Rml::ElementFormControl *>(document->GetElementById(id));
    return control ? control->GetValue() : "";
}
void Workspace::clear_secret() {
    std::fill(secret_.begin(), secret_.end(), '\0');
    secret_.clear();
    text("secret", "");
}
void Workspace::navigate(const std::string &page) {
    if (!std::regex_match(page, std::regex("[a-z-]+")))
        return;
    if (page_ == "keys" && page != "keys")
        clear_secret();
    std::ifstream input(asset_directory + "/documents/" + page + ".rml");
    if (!input)
        return;
    std::ostringstream content;
    content << input.rdbuf();
    document->GetElementById("workspace")->SetInnerRML(content.str());
    page_ = page;
    document->GetElementById("workspace")->SetScrollTop(0);
    Rml::ElementList links;
    document->GetElementsByTagName(links, "button");
    for (auto *link : links)
        if (link->HasAttribute("page")) {
            bool active = link->GetAttribute<Rml::String>("page", "") == page;
            link->SetClass("active", active);
            if (active)
                title_ = link->GetAttribute<Rml::String>("label", page);
        }
    model_.DirtyVariable("title");
    if (page == "overview")
        update_overview();
    if (page == "training-lab") {
        lab_plan_id_.clear(); lab_plan_hash_.clear();
        lab_poll_ = std::chrono::steady_clock::time_point{};
        if (auto *control = dynamic_cast<Rml::ElementFormControl *>(document->GetElementById("lab_run"))) control->SetValue(lab_run_);
    }
    if (page == "settings")
        for (auto [id, v] :
             std::vector<std::pair<std::string, std::string>>{{"gateway_url", config_.endpoint},
                                                              {"project", config_.project},
                                                              {"environment", config_.environment}})
            if (auto *control = dynamic_cast<Rml::ElementFormControl *>(document->GetElementById(id)))
                control->SetValue(v);
    if (page == "keys")
        for (auto [id, v] :
             std::vector<std::pair<std::string, std::string>>{{"key_project", config_.project},
                                                              {"key_environment", config_.environment},
                                                              {"key_days", "30"},
                                                              {"key_usage", "0"}})
            if (auto *control = dynamic_cast<Rml::ElementFormControl *>(document->GetElementById(id)))
                control->SetValue(v);
}
void Workspace::update_overview() {
    for (const auto &name : {"discovery", "filtering", "evaluation"}) {
        size_t count = 0;
        for (const auto &request : history_)
            if (request["path"] == std::string("/v1/") + name + "/jobs")
                ++count;
        text(std::string("requests-") + name, std::to_string(count));
    }
    text("metric-gateway", status_.find("online") != std::string::npos ? "Online" : "Offline");
    if (credential_count_)
        text("metric-keys", std::to_string(*credential_count_));
    if (history_.empty())
        return;
    std::string rows;
    for (auto it = history_.rbegin(); it != history_.rend(); ++it)
        rows += "<div class=\"list-row\"><span>" +
                rml_escape((*it)["method"].get<std::string>() + " " + (*it)["path"].get<std::string>()) +
                "</span><span>" + std::to_string((*it)["status"].get<int>()) + " / " +
                std::to_string((*it)["duration_ms"].get<long>()) + " ms</span></div>";
    if (auto *e = document->GetElementById("request-history"))
        e->SetInnerRML(rows);
    text("events", "Native interface initialized.\nSession requests: " + std::to_string(history_.size()) +
                       "\nResearch boundary active.");
}
void Workspace::send(std::string method, std::string path, Json body, std::string purpose) {
    if (pending_.valid()) {
        notice("A gateway request is in progress.");
        return;
    }
    notice("Request in progress...");
    auto config = config_;
    auto page = page_;
    pending_ = std::async(std::launch::async, [config, method, path, body, purpose, page]() {
        Response response;
        try {
            response = Client(config).request(method, path, body);
        } catch (const ApiError &e) {
            response = {e.status, error(e.code, e.what(), "")};
        } catch (...) {
            response = {503, error("GATEWAY_UNAVAILABLE", "Unable to complete gateway request.", "")};
        }
        return Completed{std::move(response), purpose, page, method, path};
    });
}
void Workspace::tick() {
    if (!pending_.valid() && page_ == "training-lab" && !lab_run_.empty() &&
        std::chrono::steady_clock::now() >= lab_poll_) {
        lab_poll_ = std::chrono::steady_clock::now() + std::chrono::seconds(2);
        auto path = "/v1/training-lab/runs/" + lab_run_;
        send("GET", lab_fetch_events_ ? path + "/events/" + std::to_string(lab_cursor_) : path,
             Json::object(), lab_fetch_events_ ? "lab-events" : "lab-inspect");
        lab_fetch_events_ = !lab_fetch_events_;
    }
    if (!pending_.valid() || pending_.wait_for(std::chrono::milliseconds(0)) != std::future_status::ready)
        return;
    auto done = pending_.get();
    auto &r = done.response;
    if (done.purpose.rfind("lab-", 0) == 0 && page_ == "training-lab") lab_response(done);
    bool has_secret = r.body.contains("secret");
    if (has_secret) {
        if (page_ != "keys")
            navigate("keys");
        clear_secret();
        secret_ = r.body["secret"].get<std::string>();
        r.body.erase("secret");
        text("secret", secret_);
        text("secret-warning",
             "Copy this credential now. Leaving this workspace or dismissing clears the reveal.");
    }
    history_.push_back({{"method", done.method},
                        {"path", done.path},
                        {"status", r.status},
                        {"duration_ms", r.duration_ms},
                        {"request_id", r.body.value("request_id", "")}});
    if (history_.size() > 30)
        history_.erase(history_.begin());
    if (done.purpose == "health") {
        status_ = r.status == 200 ? "Gateway online / authentication unchecked" : "Gateway disconnected";
        model_.DirtyVariable("status");
        notice(r.status == 200 ? "Local gateway connected."
                               : "Gateway offline. Start athena-gateway to connect.");
        if (r.status == 200)
            send("GET", "/v1/system/status", Json::object(), "status");
    } else {
        status_ = r.status == 503   ? "Gateway disconnected"
                  : r.status == 401 ? "Gateway online / authentication required"
                                    : "Gateway online";
        model_.DirtyVariable("status");
        notice(r.status >= 400
                   ? r.body.value("error", Json::object()).value("message", "Gateway request failed.")
                   : "Gateway request complete.");
        if ((done.page == page_ || has_secret) && done.purpose != "lab-inspect" && done.purpose != "lab-events") {
            text("response", r.body.dump(2));
            text("response-meta", "HTTP " + std::to_string(r.status) + " / " + std::to_string(r.duration_ms) +
                                      " ms / " + r.body.value("request_id", "") +
                                      " / Authorization redacted");
        }
        if (done.purpose == "keys" && r.status == 200 && r.body.contains("keys")) {
            credential_count_ = r.body["keys"].size();
            std::string list;
            for (const auto &key : r.body["keys"]) {
                list +=
                    "<div class=\"credential-row\"><strong>" + rml_escape(key["name"]) +
                    "</strong> <span class=\"badge\">" + rml_escape(key["status"]) + "</span><pre>" +
                    rml_escape(key["masked"]) + "</pre><div class=\"muted\">" +
                    rml_escape(key["project"].get<std::string>() + " / " +
                               key["environment"].get<std::string>() + " / scopes: " + key["scopes"].dump()) +
                    "<br/>Created: " + std::to_string(key["created_at"].get<long long>()) +
                    " / Expires: " + std::to_string(key["expires_at"].get<long long>()) +
                    " / Last used: " + rml_escape(key["last_used_at"].dump()) + "</div></div>";
            }
            if (auto *e = document->GetElementById("key-list"))
                e->SetInnerRML(list.empty() ? "No credentials in this project." : list);
        }
    }
    if (page_ == "overview")
        update_overview();
}
void Workspace::lab_response(const Completed &done) {
    const auto &body = done.response.body;
    if (done.response.status >= 400) return;
    if (done.purpose == "lab-profile" || done.purpose == "lab-impression")
        text("lab-knowledge", body.dump(2));
    if (done.purpose.rfind("lab-pipe-", 0) == 0) {
        text("lab-pipeline", body.dump(2));
        if (body.contains("study_id") && body.contains("preparation_hash")) {
            lab_study_ = body.value("study_id", ""); lab_study_hash_ = body.value("preparation_hash", "");
            lab_study_adapter_ = body.contains("checkpoint") && body["checkpoint"].is_object()
                                     ? body["checkpoint"].value("adapter_fingerprint", "") : "";
            if (auto *control = dynamic_cast<Rml::ElementFormControl *>(document->GetElementById("lab_study"))) control->SetValue(lab_study_);
        }
        return;
    }
    if (body.contains("comparison")) text("lab-comparison", body["comparison"].dump(2));
    if (body.contains("research")) text("lab-research", body["research"].dump(2));
    if (body.contains("feedback")) text("lab-feedback", body["feedback"].dump(2));
    if (body.contains("events")) {
        for (const auto &event : body["events"]) {
            auto seq = event.value("sequence", 0ULL);
            if (seq <= lab_cursor_) continue;
            lab_cursor_ = seq; lab_events_.push_back(event);
            if (lab_events_.size() > 80) lab_events_.erase(lab_events_.begin());
        }
        std::string stream;
        for (const auto &event : lab_events_) {
            stream += "<div class=\"panel-note\"><strong>" + rml_escape(std::to_string(event.value("sequence", 0ULL)) + " / " +
                      event.value("type", "") + " / " + event.value("state", "")) + "</strong><div class=\"muted\">" +
                      rml_escape(event.value("timestamp", "")) + "</div><pre>" + rml_escape(event.value("payload", Json::object()).dump()) + "</pre>";
            for (const auto &artifact : event.value("artifact_ids", Json::array())) {
                static const std::map<std::string, std::string> names = {{"plan.json", "plan"}, {"baseline/metrics.json", "baseline-metrics"},
                    {"candidate/metrics.json", "candidate-metrics"}, {"candidate/checkpoint_manifest.json", "checkpoint"}};
                auto found = names.find(artifact.get<std::string>());
                if (found != names.end()) stream += "<button action=\"lab-artifact-"+found->second+"\">"+rml_escape(found->first)+"</button>";
            }
            stream += "</div>";
        }
        if (auto *element = document->GetElementById("lab-events")) element->SetInnerRML(stream.empty() ? "Waiting for events." : stream);
    }
    if (!body.contains("run_id") || !body.contains("state") || !body.contains("manifest")) return;
    auto run = body.value("run_id", "");
    if (run != lab_run_) {
        lab_run_ = run; lab_cursor_ = 0; lab_events_ = Json::array();
    }
    if (auto *control = dynamic_cast<Rml::ElementFormControl *>(document->GetElementById("lab_run"))) control->SetValue(run);
    const auto &manifest = body["manifest"];
    auto state = body.value("state", "");
    auto mode = manifest["config"].value("mode", "unknown");
    std::string mode_label = body.value("fixture", false) ? "SYNTHETIC FIXTURE / CPU optimizer backend" :
                             mode == "scaffold" ? "SCAFFOLD / training disabled" : "LOCAL EXPERIMENT / measured results only";
    text("lab-mode", (state == "COMPLETE" ? "RECORDED EXPERIMENT / " : "") + mode_label);
    auto preflight = body.value("preflight", Json::object());
    text("lab-session", "Run: " + run + "\nPhase: " + state + " / Student: " + manifest["config"].value("model_id", "") +
         "\nController: " + manifest.value("teacher", Json::object()).value("model_id", "not registered") +
         " / " + manifest.value("teacher", Json::object()).value("status", "not_available") + " / Created: " + body.value("created_at", "") +
         "\nDevice: " + preflight.value("environment", Json::object()).value("device", "not probed") +
         " / Ready: " + preflight.value("ready", Json()).dump() + "\nError: " + body.value("error", Json()).dump());
    std::string phases;
    for (const auto &phase : body.value("phase_map", Json::array())) phases += phase.value("phase", "") + " [" + phase.value("status", "") + "]  ";
    text("lab-map", phases);
    if (body.contains("plan") && body["plan"].is_object()) {
        text("lab-plan", body["plan"].dump(2));
        if (body.contains("plan_hash") && body["plan_hash"].is_string() && body["plan_hash"].get<std::string>() != lab_plan_hash_)
            if (auto *editor = dynamic_cast<Rml::ElementFormControl *>(document->GetElementById("lab_plan_editor"))) editor->SetValue(body["plan"].dump(2));
        lab_plan_id_ = body["plan"].value("plan_id", "");
        if (body.contains("plan_hash") && body["plan_hash"].is_string()) lab_plan_hash_ = body["plan_hash"].get<std::string>();
    } else { lab_plan_id_.clear(); lab_plan_hash_.clear(); text("lab-plan", "No plan submitted."); }
    text("lab-student", "Base: " + manifest["model"].dump(2) + "\nStudent counters: " + body.value("student", Json()).dump(2) +
         "\nConfiguration: " + manifest["config"]["hyperparameters"].dump(2) + "\nCandidate: " +
         (state == "COMPLETE" ? "Reload verified; inspect candidate/checkpoint_manifest.json" : "Availability is reported by checkpoint events."));
    std::string metrics = "Step | Training loss | Validation loss | Tokens | Step seconds | GPU bytes\n";
    for (const auto &m : body.value("metrics", Json::array()))
        metrics += m.value("step", Json()).dump() + " | " + m.value("training_loss", Json()).dump() + " | " +
                   m.value("validation_loss", Json()).dump() + " | " + m.value("tokens", Json()).dump() + " | " +
                   m.value("step_seconds", Json()).dump() + " | " + m.value("gpu_memory_bytes", Json()).dump() + "\n";
    text("lab-metrics", metrics);
    Rml::ElementList buttons; document->GetElementsByTagName(buttons, "button");
    for (auto *button : buttons) {
        auto action = button->GetAttribute<Rml::String>("action", "");
        bool enabled = true, managed = true;
        if (action == "lab-start") enabled = state == "CREATED";
        else if (action == "lab-approve") enabled = state == "AWAITING_APPROVAL" && !lab_plan_hash_.empty() && mode != "scaffold";
        else if (action == "lab-pause") enabled = state == "TRAINING";
        else if (action == "lab-resume") enabled = state == "PAUSED";
        else if (action == "lab-reject") enabled = state == "AWAITING_APPROVAL";
        else if (action == "lab-propose") enabled = state == "PROPOSAL";
        else if (action == "lab-promote") enabled = state == "COMPLETE";
        else if (action == "lab-cancel") enabled = state != "COMPLETE" && state != "CANCELLED" && state != "FAILED" && state != "BUDGET_EXCEEDED";
        else managed = false;
        if (managed) { if (enabled) button->RemoveAttribute("disabled"); else button->SetAttribute("disabled", true); }
    }
}
void Workspace::ProcessEvent(Rml::Event &event) {
    auto *element = event.GetTargetElement();
    if (event.GetType() == "change" && element->GetId() == "search") {
        auto query = value("search");
        std::transform(query.begin(), query.end(), query.begin(),
                       [](unsigned char c) { return std::tolower(c); });
        Rml::ElementList buttons;
        document->GetElementsByTagName(buttons, "button");
        for (auto *button : buttons)
            if (button->HasAttribute("page")) {
                auto label = button->GetAttribute<Rml::String>("label", "");
                std::transform(label.begin(), label.end(), label.begin(),
                               [](unsigned char c) { return std::tolower(c); });
                button->SetProperty("display", label.find(query) != std::string::npos ? "block" : "none");
            }
        return;
    }
    if (event.GetType() != "click")
        return;
    while (element && !element->HasAttribute("action") && !element->HasAttribute("page"))
        element = element->GetParentNode();
    if (!element)
        return;
    if (element->HasAttribute("page")) {
        navigate(element->GetAttribute<Rml::String>("page", "overview"));
        return;
    }
    try {
        action(element->GetAttribute<Rml::String>("action", ""));
    } catch (const ApiError &e) {
        notice(e.what());
        text("response", error(e.code, e.what(), "").dump(2));
    } catch (...) {
        notice("Check the form values and enter valid JSON or whole numbers.");
    }
}
void Workspace::action(const std::string &action) {
    if (action.rfind("lab-", 0) == 0) {
        if (pending_.valid()) { notice("A gateway request is in progress."); return; }
        auto command = action.substr(4);
        std::string path = "/v1/training-lab";
        Json body = Json::object();
        std::string method = "GET";
        if (command == "create" || command == "register") {
            method = "POST";
            body = parse_payload(value(command == "create" ? "lab_config" : "lab_registration"));
            path += command == "create" ? "/runs" : "/models";
        } else if (command.rfind("pipe-", 0) == 0) {
            auto verb = command.substr(5);
            if (verb == "readiness") { method = "POST"; path += "/readiness"; }
            else if (verb == "datasets") { method = "POST"; path += "/datasets/prepare"; }
            else if (verb == "studies") path += "/controller";
            else if (verb == "prepare") { method = "POST"; path += "/controller/prepare"; body = parse_payload(value("lab_controller")); }
            else {
                auto study = value("lab_study");
                if (!std::regex_match(study, std::regex("[A-Za-z0-9_-]{1,96}")))
                    throw ApiError(400, "INVALID_REQUEST", "Enter a valid controller study identifier.");
                path += "/controller/" + study;
                if (verb != "status") { method = "POST"; path += "/" + verb; }
                if (verb == "approve" || verb == "start" || verb == "promote") {
                    // Bind the decision to exactly what is on screen.
                    if (study != lab_study_ || lab_study_hash_.empty())
                        throw ApiError(400, "INVALID_REQUEST", "Open and review the controller study first.");
                    if (verb == "promote") {
                        if (lab_study_adapter_.empty()) throw ApiError(400, "INVALID_REQUEST", "No evaluated controller adapter is available.");
                        body = {{"adapter_fingerprint", lab_study_adapter_}};
                    } else body = {{"preparation_hash", lab_study_hash_}};
                }
                if (verb == "start") {
                    if (value("lab_train") != "TRAIN")
                        throw ApiError(400, "CONFIRMATION_REQUIRED", "Type TRAIN to start controller weight updates.");
                    body["execute"] = true;
                }
            }
        } else if (command == "status") path += "/status";
        else if (command == "list") path += "/runs";
        else if (command == "models") path += "/models";
        else if (command == "profile" || command == "impression") {
            method = "POST"; path += "/knowledge/"+command;
            body = command == "profile" ? Json{{"scope", parse_payload(value("lab_scope"))}}
                                         : Json{{"evidence_id", value("lab_evidence_id")}};
        } else {
            auto run = value("lab_run");
            if (run.empty()) run = lab_run_;
            if (!std::regex_match(run, std::regex("[A-Za-z0-9_-]{1,96}")))
                throw ApiError(400, "INVALID_REQUEST", "Enter a valid run identifier.");
            if (run != lab_run_) {
                lab_run_ = run; lab_cursor_ = 0; lab_events_ = Json::array();
                lab_plan_id_.clear(); lab_plan_hash_.clear();
            }
            path += "/runs/"+run;
            if (command.rfind("artifact-", 0) == 0) path += "/artifact/"+command.substr(9);
            else if (command != "load") path += "/"+command;
            if (command != "load" && command != "report" && command != "comparison" && command != "evidence" &&
                command != "research" && command != "feedback" && command.rfind("artifact-", 0) != 0) method = "POST";
            if (command == "approve") {
                if (lab_plan_id_.empty()) throw ApiError(400, "INVALID_REQUEST", "Open and review the plan first.");
                body = {{"plan_id", lab_plan_id_}, {"plan_hash", lab_plan_hash_}};
            }
            if (command == "plan") body = {{"plan", parse_payload(value("lab_plan_editor"))}};
            if (command == "promote" && value("lab_promote") != "PROMOTE")
                throw ApiError(400, "CONFIRMATION_REQUIRED", "Type PROMOTE to register this candidate checkpoint.");
        }
        lab_poll_ = std::chrono::steady_clock::now() + std::chrono::seconds(2);
        send(method, path, body, action);
    } else if (action == "collapse")
        document->SetClass("compact", !document->IsClassSet("compact"));
    else if (action == "open-playground")
        navigate("playground");
    else if (action == "show-create")
        document->GetElementById("create-dialog")->SetProperty("display", "block");
    else if (action == "hide-create")
        document->GetElementById("create-dialog")->SetProperty("display", "none");
    else if (action == "dismiss")
        notice("");
    else if (action == "dismiss-secret") {
        clear_secret();
        text("secret-warning", "Secret dismissed. Rotate for a new secret.");
    } else if (action == "copy-secret") {
        if (!secret_.empty()) {
            Rml::GetSystemInterface()->SetClipboardText(secret_);
            notice("Secret copied. Clear clipboard after storing it securely.");
        }
    } else if (action == "list-keys")
        send("GET", "/v1/keys", Json::object(), "keys");
    else if (action == "create-key") {
        Json scopes = Json::array();
        Rml::ElementList inputs;
        document->GetElementsByTagName(inputs, "input");
        for (auto *input : inputs)
            if (input->GetAttribute<Rml::String>("name", "") == "scope" && input->HasAttribute("checked"))
                scopes.push_back(input->GetAttribute<Rml::String>("value", ""));
        auto days = number(value("key_days"), 30);
        if (days < 1 || days > 365)
            throw ApiError(400, "INVALID_REQUEST", "Expiration must be 1-365 days.");
        send("POST", "/v1/keys",
             {{"name", value("key_name")},
              {"project", value("key_project")},
              {"environment", value("key_environment")},
              {"scopes", scopes},
              {"expires_at", std::time(nullptr) + days * 86400},
              {"usage_limit", number(value("key_usage"), 0)}},
             "create");
    } else if (action == "rotate-key" || action == "revoke-key") {
        if (value("confirm") != "CONFIRM")
            throw ApiError(400, "CONFIRMATION_REQUIRED", "Type CONFIRM to rotate or revoke.");
        auto id = value("key_id");
        if (!std::regex_match(id, std::regex("[0-9a-f]{24}")))
            throw ApiError(400, "INVALID_REQUEST", "Enter a valid public credential identifier.");
        if (action == "rotate-key")
            send("POST", "/v1/keys/" + id + "/rotate",
                 {{"transition_seconds", number(value("transition"), 0)}}, "rotate");
        else
            send("DELETE", "/v1/keys/" + id, Json::object(), "revoke");
    } else if (action == "refresh-status")
        send("GET", "/health", Json::object(), "health");
    else if (action == "apply-settings") {
        auto config = config_;
        config.endpoint = value("gateway_url");
        config.project = value("project");
        config.environment = value("environment");
        save_config(config);
        config_ = config;
        notice("Connection settings saved.");
    } else if (action == "resize-nav") {
        auto width = number(value("nav_width"), 220);
        if (width < 160 || width > 360)
            throw ApiError(400, "INVALID_REQUEST", "Navigation width must be 160-360 dp.");
        document->GetElementById("sidebar")->SetProperty("width", std::to_string(width) + "dp");
    } else if (action.rfind("submit-", 0) == 0) {
        auto page = action.substr(7);
        Json body = Json::object();
        std::string path = "/v1/" + page + "/jobs";
        if (page == "discovery") {
            for (auto id : {"objective", "model_id", "architecture", "capabilities", "modality", "sources",
                            "existing_datasets", "output_format"}) {
                auto v = value(id);
                if (!v.empty())
                    body[id] = v;
            }
            body["target_samples"] = number(value("target_samples"), 5000);
            body["constraints"] = {{"license_policy", value("license_policy")},
                                   {"max_download_bytes", number(value("max_download_bytes"), 1000000000)}};
        } else if (page == "filtering") {
            for (auto id : {"dataset_id", "modality", "schema_requirements", "duplicates", "missing_values",
                            "labels", "license_policy", "quality_constraints", "output_format"}) {
                auto v = value(id);
                if (!v.empty())
                    body[id] = v;
            }
        } else if (page == "evaluation") {
            for (auto id : {"dataset_id", "model_id", "objective"})
                body[id] = value(id);
            if (!value("evaluation").empty())
                body["evaluation"] = parse_payload(value("evaluation"));
        }
        for (const auto &route : routes())
            if (route.method == "POST" && route.path == path)
                validate_request(route, body);
        send("POST", path, body);
    } else if (action == "register-model") {
        Json body = {{"model_id", value("model_id")}};
        if (!value("architecture").empty())
            body["architecture"] = value("architecture");
        for (const auto &route : routes())
            if (route.path == "/v1/models" && route.method == "POST")
                validate_request(route, body);
        send("POST", "/v1/models", body);
    } else if (action == "playground-send") {
        auto endpoint = value("endpoint"), method = value("method");
        Json body = Json::object();
        if (method == "POST") {
            if (value("request_body").empty())
                throw ApiError(400, "INVALID_REQUEST", "Enter a JSON request body.");
            body = parse_payload(value("request_body"));
        }
        send(method, endpoint, body);
    } else if (action == "terminal-run") {
        auto command = value("terminal_command");
        send("GET", command == "status"            ? "/v1/system/status"
                    : command == "research status" ? "/v1/system/capabilities"
                                                   : "/v1/datasets");
    } else if (action.rfind("example-", 0) == 0) {
        auto kind = action.substr(8);
        if (kind == "curl")
            last_example_ =
                "curl -H \"Authorization: Bearer $ATHENA_API_KEY\" \"$ATHENA_BASE_URL/v1/system/status\"";
        else if (kind == "python")
            last_example_ = "import os, requests\nr = requests.get(os.environ['ATHENA_BASE_URL'] + "
                            "'/v1/system/status', headers={'Authorization': 'Bearer ' + "
                            "os.environ['ATHENA_API_KEY']}, timeout=10)\nprint(r.json())";
        else if (kind == "typescript")
            last_example_ = "const r = await fetch(process.env.ATHENA_BASE_URL + '/v1/system/status', { "
                            "headers: { Authorization: `Bearer ${process.env.ATHENA_API_KEY}` }, signal: "
                            "AbortSignal.timeout(10000) });\nconsole.log(await r.json());";
        else
            last_example_ = "athena status --json";
        text("example", last_example_);
    } else if (action == "copy-example") {
        Rml::GetSystemInterface()->SetClipboardText(last_example_.empty() ? "athena status --json"
                                                                          : last_example_);
        notice("Integration example copied.");
    }
}
void Workspace::self_test() {
    for (const auto &page :
         {"overview", "discovery", "filtering", "evaluation", "datasets", "models", "skill-gaps",
          "intelligence", "training-lab", "keys", "playground", "terminal", "architecture", "documentation", "settings"}) {
        navigate(page);
        context_->Update();
        if (page_ != page)
            throw std::runtime_error("Navigation self-test failed");
    }
    navigate("discovery");
    auto *input = dynamic_cast<Rml::ElementFormControl *>(document->GetElementById("objective"));
    if (!input)
        throw std::runtime_error("Missing discovery form");
    input->SetValue("Native form test");
    if (value("objective") != "Native form test")
        throw std::runtime_error("Native form test failed");
    navigate("keys");
    action("show-create");
    context_->Update();
    if (document->GetElementById("create-dialog")->GetProperty<Rml::String>("display") == "none")
        throw std::runtime_error("Credential dialog failed");
    action("hide-create");
    navigate("overview");
    auto set = [&](const std::string &id, const std::string &content) {
        auto *control = dynamic_cast<Rml::ElementFormControl *>(document->GetElementById(id));
        if (!control)
            throw std::runtime_error("Self-test control missing");
        control->SetValue(content);
    };
    navigate("discovery");
    input = dynamic_cast<Rml::ElementFormControl *>(document->GetElementById("objective"));
    input->SetValue("");
    input->Focus();
    context_->ProcessTextInput("Keyboard input");
    if (value("objective") != "Keyboard input")
        throw std::runtime_error("Keyboard text input failed");
    set("search", "evaluation");
    Rml::Dictionary parameters;
    document->GetElementById("search")->DispatchEvent("change", parameters);
    set("search", "");
    document->GetElementById("search")->DispatchEvent("change", parameters);
    action("collapse");
    if (!document->IsClassSet("compact"))
        throw std::runtime_error("Navigation collapse failed");
    action("collapse");
    auto original_scale = context_->GetDensityIndependentPixelRatio();
    context_->SetDensityIndependentPixelRatio(1.f);
    context_->Update();
    context_->SetDensityIndependentPixelRatio(2.f);
    context_->Update();
    context_->SetDensityIndependentPixelRatio(original_scale);
    Rml::ElementList navigation;
    document->GetElementsByTagName(navigation, "button");
    for (auto *e : navigation)
        if (e->GetAttribute<Rml::String>("page", "") == "evaluation") {
            context_->Update();
            auto position = e->GetAbsoluteOffset();
            context_->ProcessMouseMove(static_cast<int>(position.x + 12), static_cast<int>(position.y + 12),
                                       0);
            context_->ProcessMouseButtonDown(0, 0);
            context_->ProcessMouseButtonUp(0, 0);
            context_->Update();
            break;
        }
    if (page_ != "evaluation")
        throw std::runtime_error("Mouse navigation test failed");
    if (std::getenv("ATHENA_UI_TEST_GATEWAY")) {
        auto wait = [&]() {
            auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(25);
            while (pending_.valid()) {
                tick();
                context_->Update();
                if (std::chrono::steady_clock::now() > deadline)
                    throw std::runtime_error("UI request timed out");
                std::this_thread::sleep_for(std::chrono::milliseconds(5));
            }
        };
        wait();
        navigate("keys");
        action("show-create");
        set("key_name", "Disposable UI test");
        Rml::ElementList inputs;
        document->GetElementsByTagName(inputs, "input");
        for (auto *e : inputs)
            if (e->GetAttribute<Rml::String>("value", "") == "system:read")
                e->SetAttribute("checked", true);
        action("create-key");
        wait();
        if (secret_.size() != 98)
            throw std::runtime_error("UI credential creation failed");
        auto original = secret_;
        auto id = secret_.substr(9, 24);
        action("list-keys");
        wait();
        if (document->GetElementById("key-list")->GetInnerRML().find(original) != std::string::npos)
            throw std::runtime_error("UI list leaked secret");
        set("key_id", id);
        set("confirm", "CONFIRM");
        set("transition", "0");
        action("rotate-key");
        wait();
        if (secret_.empty() || secret_ == original)
            throw std::runtime_error("UI credential rotation failed");
        set("key_id", secret_.substr(9, 24));
        action("revoke-key");
        wait();
        action("dismiss-secret");
        if (!secret_.empty())
            throw std::runtime_error("Secret dismissal failed");
        std::fill(original.begin(), original.end(), '\0');
        navigate("evaluation");
        set("dataset_id", "test-dataset");
        set("model_id", "test-model");
        set("objective", "Test integration");
        action("submit-evaluation");
        wait();
        if (document->GetElementById("response")->GetInnerRML().find("RESEARCH_MODULE_NOT_IMPLEMENTED") ==
            std::string::npos)
            throw std::runtime_error("UI backend boundary failed");
        navigate("discovery");
        context_->Update();
        set("objective", "Test discovery contract");
        set("model_id", "test-model");
        action("submit-discovery");
        wait();
        if (document->GetElementById("response")->GetInnerRML().find("RESEARCH_MODULE_NOT_IMPLEMENTED") ==
            std::string::npos)
            throw std::runtime_error("Discovery UI contract failed");
        navigate("filtering");
        context_->Update();
        set("dataset_id", "test-dataset");
        action("submit-filtering");
        wait();
        if (document->GetElementById("response")->GetInnerRML().find("RESEARCH_MODULE_NOT_IMPLEMENTED") ==
            std::string::npos)
            throw std::runtime_error("Filtering UI contract failed");
        navigate("playground");
        context_->Update();
        set("method", "POST");
        set("endpoint", "/v1/evaluation/jobs");
        action("playground-send");
        wait();
        if (document->GetElementById("response-meta")->GetInnerRML().find("HTTP 501") == std::string::npos)
            throw std::runtime_error("Playground JSON editor integration failed");
        if (std::getenv("ATHENA_UI_TEST_LAB")) {
            navigate("training-lab");
            action("lab-create"); wait();
            if (lab_run_.empty()) throw std::runtime_error("Training Lab run creation failed");
            action("lab-start"); wait();
            auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(12);
            while (lab_plan_hash_.empty() && std::chrono::steady_clock::now() < deadline) {
                tick(); context_->Update(); std::this_thread::sleep_for(std::chrono::milliseconds(10));
            }
            wait();
            if (lab_plan_hash_.empty()) throw std::runtime_error("Training Lab plan polling failed");
            if (document->GetElementById("lab-mode")->GetInnerRML().find("SCAFFOLD") == std::string::npos)
                throw std::runtime_error("Training Lab scaffold label failed");
            send("GET", "/v1/training-lab/runs/"+lab_run_+"/events/0", Json::object(), "lab-events"); wait();
            if (document->GetElementById("lab-events")->GetInnerRML().find("lab-artifact-plan") == std::string::npos)
                throw std::runtime_error("Training Lab artifact links failed");
            action("lab-artifact-plan"); wait();
            if (document->GetElementById("response")->GetInnerRML().find("artifact_id") == std::string::npos)
                throw std::runtime_error("Training Lab artifact retrieval failed");
            action("lab-evidence"); wait();
            action("lab-research"); wait();
            if (document->GetElementById("lab-research")->GetInnerRML().find("not_available") == std::string::npos)
                throw std::runtime_error("Research unavailable-state binding failed");
            action("lab-feedback"); wait();
            if (document->GetElementById("lab-feedback")->GetInnerRML().find("not_available") == std::string::npos)
                throw std::runtime_error("Feedback unavailable-state binding failed");
            action("lab-pipe-readiness"); wait();
            if (document->GetElementById("lab-pipeline")->GetInnerRML().find("PRETRAINING_READINESS") == std::string::npos)
                throw std::runtime_error("Pipeline readiness binding failed");
            action("lab-pipe-studies"); wait();
            if (document->GetElementById("lab-pipeline")->GetInnerRML().find("studies") == std::string::npos)
                throw std::runtime_error("Controller study binding failed");
            action("lab-report"); wait();
            action("lab-cancel"); wait();
            if (document->GetElementById("lab-session")->GetInnerRML().find("CANCELLED") == std::string::npos)
                throw std::runtime_error("Training Lab cancellation binding failed");
        }
    }
    navigate("overview");
}
} // namespace athena
