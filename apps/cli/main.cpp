#include "communication/client/client.hpp"
#include "conversation.hpp"
#include "hardware_palace/palace.hpp"
#include <CLI/CLI.hpp>
#include <ctime>
#include <iostream>
#include <fstream>
#include <sstream>
#include <map>
#include <memory>
#include <regex>
using namespace athena;
namespace {
std::string read_stdin() {
    std::string value;
    char ch;
    while (std::cin.get(ch)) {
        if (value.size() >= 65536)
            throw ApiError(400, "INVALID_REQUEST", "Input exceeds 64 KiB.");
        value += ch;
    }
    return value;
}
int exit_for(int status) {
    if (status < 400)
        return 0;
    if (status == 400)
        return 2;
    if (status == 401)
        return 3;
    if (status == 403)
        return 4;
    if (status == 501)
        return 5;
    if (status == 503)
        return 6;
    return 1;
}
struct Options {
    std::string data, id, name = "Training pipeline", objective, model, dataset, modality = "text",
                          config_key, config_value;
    std::vector<std::string> scopes;
    long long samples = 5000, days = 30, usage = 0, transition = 0;
    bool confirm = false, token_stdin = false;
};
} // namespace
int main(int argc, char **argv) {
    CLI::App app{"ATHENA native infrastructure client. Research operations report actual availability.",
                 "athena"};
    app.set_version_flag("--version", "ATHENA 0.1.0");
    app.require_subcommand(0, 1);
    bool json = false, quiet = false, verbose = false, no_color = false;
    ClientConfig config;
    // Read configuration after parsing so --help works even with a broken config file.
    std::string endpoint, project, environment;
    int timeout = 0;
    app.add_flag("--json", json, "Machine-readable JSON; never interactive");
    app.add_flag("--quiet", quiet, "Suppress successful output");
    app.add_flag("--verbose", verbose, "Sanitized request diagnostics on stderr");
    app.add_flag("--no-color", no_color, "Disable color (output is uncolored by default)");
    app.add_option("--endpoint", endpoint, "Loopback gateway URL");
    app.add_option("--project", project, "Project identifier");
    app.add_option("--environment", environment, "test or live")->check(CLI::IsMember({"test", "live"}));
    app.add_option("--timeout", timeout, "Timeout seconds")->check(CLI::Range(1, 60));
    std::string selected;
    Options opts;
    std::string lab_config, lab_plan_id, lab_plan_hash;
    long long lab_after = 0;
    bool lab_execute = false;
    hardware_palace::CliOptions hardware_options;
    auto *hardware = app.add_subcommand("hardware", "Local hardware graph, read-only counters and explicit characterization");
    hardware->fallthrough();
    hardware_palace::register_commands(*hardware, hardware_options);
    auto leaf = [&](CLI::App *parent, const std::string &name, const std::string &command,
                    const std::string &description) {
        auto *item = parent->add_subcommand(name, description);
        item->fallthrough();
        item->callback([&, command] { selected = command; });
        return item;
    };
    auto group = [&](const std::string &name) {
        auto *item = app.add_subcommand(name);
        item->fallthrough();
        item->require_subcommand(1);
        return item;
    };
    leaf(&app, "status", "status", "Gateway and backend availability");
    leaf(&app, "chat", "chat", "Open the conversational training-data workspace");
    leaf(&app, "doctor", "doctor", "Inspect local configuration and gateway connectivity");
    leaf(group("gateway"), "status", "status", "Gateway availability");
    leaf(group("research"), "status", "research", "Research module capabilities");
    auto *cfg = group("config");
    auto *lab = group("lab");
    for (const auto &name : {"status", "list", "models", "register", "create", "inspect", "start", "preflight",
                             "events", "approve", "pause", "resume", "cancel", "reject", "propose", "promote", "report", "comparison", "evidence", "research", "feedback"}) {
        auto *item = leaf(lab, name, std::string("lab-")+name, "Training Lab via the authenticated gateway");
        std::string command = name;
        if (command == "register" || command == "create") item->add_option("--config", lab_config)->required();
        else if (command != "status" && command != "list" && command != "models") item->add_option("run_id", opts.id)->required();
        if (command == "approve") {
            item->add_option("--plan-id", lab_plan_id)->required();
            item->add_option("--plan-hash", lab_plan_hash)->required();
        }
        if (command == "events") item->add_option("--after", lab_after)->check(CLI::NonNegativeNumber);
    }
    // Pre-training pipeline: name -> resource. A config file is the exact JSON request body.
    static const std::map<std::string, std::string> pipeline_posts = {
        {"readiness", "/readiness"}, {"data-prepare", "/datasets/prepare"}, {"data-validate", "/datasets/validate"},
        {"data-manifest", "/datasets/manifest"}, {"data-export", "/datasets/export"},
        {"controller-prepare", "/controller/prepare"}, {"tool", "/tools"}, {"agent", "/agent"},
        {"protected-register", "/protected"}};
    for (const auto &[name, resource] : pipeline_posts) {
        auto *item = leaf(lab, name, "pipeline-" + name, "Pre-training pipeline via the authenticated gateway");
        auto *option = item->add_option("--config", lab_config, "JSON request file");
        if (name != "readiness") option->required();
    }
    leaf(lab, "controller-list", "pipeline-controller-list", "List controller studies");
    for (const std::string name : {"controller-status", "controller-approve", "controller-start", "controller-evaluate",
                                   "controller-promote", "controller-cancel", "session", "final-evaluate"}) {
        auto *item = leaf(lab, name, "pipeline-" + name, "Pre-training pipeline via the authenticated gateway");
        item->add_option("id", opts.id)->required();
        if (name == "controller-approve" || name == "controller-start" || name == "controller-promote" || name == "final-evaluate")
            item->add_option("--hash", lab_plan_hash, "Exact hash being approved")->required();
        if (name == "final-evaluate") item->add_option("--protocol-id", lab_plan_id)->required();
        if (name == "controller-start" || name == "final-evaluate")
            item->add_flag("--execute", lab_execute, "Owner confirmation that this really runs");
    }
    leaf(cfg, "show", "config-show", "Show non-secret configuration");
    auto *set = leaf(cfg, "set", "config-set", "Set endpoint, project, environment or timeout");
    set->add_option("key", opts.config_key)
        ->required()
        ->check(CLI::IsMember({"endpoint", "project", "environment", "timeout"}));
    set->add_option("value", opts.config_value)->required();
    auto *auth = group("auth");
    auto *login =
        leaf(auth, "login", "auth-login", "Read a credential from stdin and save to OS secure storage");
    login->add_flag("--token-stdin", opts.token_stdin)->required();
    leaf(auth, "status", "auth-status", "Inspect current identity");
    leaf(auth, "logout", "auth-logout", "Remove credential from OS secure storage");
    auto *keys = group("keys");
    auto *create = leaf(keys, "create", "keys-create", "Create a scoped credential; secret is returned once");
    create->add_option("--name", opts.name);
    create->add_option("--scope", opts.scopes, "Repeat for each allowed permission")->required();
    create->add_option("--expires-days", opts.days)->check(CLI::Range(1LL, 365LL));
    create->add_option("--usage-limit", opts.usage)->check(CLI::NonNegativeNumber);
    leaf(keys, "list", "keys-list", "List masked credential metadata");
    for (auto command : {"inspect", "revoke", "rotate"}) {
        auto *item =
            leaf(keys, command, std::string("keys-") + command, "Manage a credential by public identifier");
        item->add_option("id", opts.id)->required();
        if (std::string(command) != "inspect")
            item->add_flag("--confirm", opts.confirm, "Required explicit confirmation")->required();
        if (std::string(command) == "rotate")
            item->add_option("--transition-seconds", opts.transition)->check(CLI::Range(0LL, 3600LL));
    }
    for (auto command : {"discover", "filter", "evaluate"}) {
        auto *item = leaf(&app, command, command, "Validate and submit a reserved research request");
        item->add_option("--data", opts.data, "JSON object, or - to read stdin");
        item->add_option("--objective", opts.objective);
        item->add_option("--model-id", opts.model);
        item->add_option("--dataset-id", opts.dataset);
        item->add_option("--modality", opts.modality);
        item->add_option("--samples", opts.samples)->check(CLI::PositiveNumber);
    }
    auto *datasets = group("datasets");
    leaf(datasets, "list", "datasets-list", "List datasets");
    for (auto command : {"inspect", "export"}) {
        auto *item = leaf(datasets, command, std::string("datasets-") + command,
                          "Inspect a reserved dataset resource");
        item->add_option("id", opts.id)->required();
    }
    auto *models = group("models");
    auto *reg = leaf(models, "register", "models-register", "Register downstream model metadata");
    reg->add_option("--data", opts.data, "JSON or - for stdin")->required();
    auto *inspect = leaf(models, "inspect", "models-inspect", "Inspect model metadata");
    inspect->add_option("id", opts.id)->required();
    auto *feedback = leaf(group("feedback"), "submit", "feedback", "Submit measured feedback");
    feedback->add_option("--data", opts.data, "JSON or - for stdin")->required();
    if (argc == 1 && !interactive_terminal()) {
        std::cout << app.help();
        return 0;
    }
    try {
        app.parse(argc, argv);
    } catch (const CLI::ParseError &e) {
        if (json && e.get_exit_code() != 0) {
            std::cout
                << error("INVALID_ARGUMENTS", "Invalid command-line arguments. Run athena --help.", "").dump()
                << '\n';
            return 2;
        }
        return app.exit(e);
    }
    auto output = [&](const Json &value, bool is_error = false) {
        if (quiet && !is_error)
            return;
        auto &stream = (!json && is_error) ? std::cerr : std::cout;
        stream << value.dump(json ? -1 : 2) << '\n';
    };
    try {
        if (!hardware_options.command.empty())
            return hardware_palace::execute_cli(hardware_options, json, quiet);
        config = load_config();
        if (!endpoint.empty())
            config.endpoint = endpoint;
        if (!project.empty())
            config.project = project;
        if (!environment.empty())
            config.environment = environment;
        if (timeout)
            config.timeout = timeout;
        Client::validate_endpoint(config.endpoint);
        if (selected.empty() || selected == "chat") {
            if (json || !interactive_terminal())
                throw ApiError(400, "INTERACTIVE_TERMINAL_REQUIRED",
                               "Conversational mode requires a terminal and does not support --json. Use the "
                               "automation subcommands for scripts.");
            return run_conversation(config, no_color);
        }
        auto config_json = [&]() {
            return Json{{"endpoint", config.endpoint},
                        {"project", config.project},
                        {"environment", config.environment},
                        {"timeout", config.timeout}};
        };
        if (selected == "config-show") {
            output(config_json());
            return 0;
        }
        if (selected == "config-set") {
            if (opts.config_key == "endpoint")
                config.endpoint = opts.config_value;
            else if (opts.config_key == "project")
                config.project = opts.config_value;
            else if (opts.config_key == "environment")
                config.environment = opts.config_value;
            else
                config.timeout = std::stoi(opts.config_value);
            save_config(config);
            output(config_json());
            return 0;
        }
        if (selected == "auth-logout") {
            forget_client_credential();
            output({{"status", "logged_out"},
                    {"environment_override_present", std::getenv("ATHENA_API_KEY") != nullptr}});
            return 0;
        }
        if (selected == "auth-login") {
            auto token = read_stdin();
            while (!token.empty() && (token.back() == '\n' || token.back() == '\r'))
                token.pop_back();
            if (token.empty() || token.find_first_of("\r\n") != std::string::npos)
                throw ApiError(400, "INVALID_REQUEST", "Provide one credential line on stdin.");
            auto response = Client(config, token).request("GET", "/v1/auth/status");
            if (response.status >= 400) {
                output(response.body, true);
                return exit_for(response.status);
            }
            store_client_credential(token);
            std::fill(token.begin(), token.end(), '\0');
            output({{"status", "logged_in"}, {"storage", "OS credential store"}});
            return 0;
        }
        Client client(config);
        std::string method = "GET", path = "/v1/system/status";
        Json body = Json::object();
        if (!opts.data.empty()) {
            auto text = opts.data == "-" ? read_stdin() : opts.data;
            body = parse_payload(text);
        }
        if (selected.rfind("pipeline-", 0) == 0) {
            auto command = selected.substr(9);
            path = "/v1/training-lab";
            auto post = pipeline_posts.find(command);
            if (post != pipeline_posts.end()) {
                method = "POST"; path += post->second;
                if (!lab_config.empty()) {
                    std::ifstream input(lab_config, std::ios::binary);
                    if (!input) throw ApiError(400, "INVALID_REQUEST", "Cannot read lab configuration.");
                    std::string raw(65537, '\0'); input.read(raw.data(), raw.size()); raw.resize(input.gcount());
                    body = parse_payload(raw);
                }
            } else if (command == "controller-list") path += "/controller";
            else {
                if (!std::regex_match(opts.id, std::regex("[A-Za-z0-9_-]{1,96}")))
                    throw ApiError(400, "INVALID_REQUEST", "Invalid identifier.");
                if (command == "session") path += "/sessions/" + opts.id;
                else if (command == "final-evaluate") {
                    method = "POST"; path += "/runs/" + opts.id + "/final-evaluate";
                    body = {{"protocol_id", lab_plan_id}, {"expected_hash", lab_plan_hash}, {"execute", lab_execute}};
                } else {
                    auto verb = command.substr(11); // after "controller-"
                    path += "/controller/" + opts.id;
                    if (verb != "status") { method = "POST"; path += "/" + verb; }
                    if (verb == "approve" || verb == "start") body = {{"preparation_hash", lab_plan_hash}};
                    if (verb == "start") body["execute"] = lab_execute;
                    if (verb == "promote") body = {{"adapter_fingerprint", lab_plan_hash}};
                }
            }
        } else if (selected.rfind("lab-", 0) == 0) {
            auto command = selected.substr(4);
            path = "/v1/training-lab";
            if (command == "status") path += "/status";
            else if (command == "models" || command == "register") path += "/models";
            else path += "/runs";
            if (command == "register" || command == "create") {
                std::ifstream input(lab_config, std::ios::binary);
                if (!input) throw ApiError(400, "INVALID_REQUEST", "Cannot read lab configuration.");
                std::string raw(65537, '\0'); input.read(raw.data(), raw.size()); raw.resize(input.gcount());
                body = parse_payload(raw); method = "POST";
            } else if (command != "status" && command != "list" && command != "models") {
                if (!std::regex_match(opts.id, std::regex("[A-Za-z0-9_-]{1,96}")))
                    throw ApiError(400, "INVALID_REQUEST", "Invalid run identifier.");
                path += "/"+opts.id;
                if (command != "inspect") path += "/"+command;
                if (command == "events") path += "/"+std::to_string(lab_after);
                if (command != "inspect" && command != "events" && command != "report" && command != "comparison" && command != "evidence" && command != "research" && command != "feedback")
                    method = "POST";
                if (command == "approve") body = {{"plan_id", lab_plan_id}, {"plan_hash", lab_plan_hash}};
            }
        } else if (selected == "research")
            path = "/v1/system/capabilities";
        else if (selected == "doctor")
            path = "/health";
        else if (selected == "auth-status")
            path = "/v1/auth/status";
        else if (selected == "keys-create") {
            if (quiet)
                throw ApiError(400, "INVALID_REQUEST",
                               "Creation requires visible one-time secret output; remove --quiet.");
            method = "POST";
            path = "/v1/keys";
            body = {{"name", opts.name},
                    {"project", config.project},
                    {"environment", config.environment},
                    {"scopes", opts.scopes},
                    {"expires_at", std::time(nullptr) + opts.days * 86400},
                    {"usage_limit", opts.usage}};
        } else if (selected == "keys-list")
            path = "/v1/keys";
        else if (selected.rfind("keys-", 0) == 0) {
            if (!std::regex_match(opts.id, std::regex("[0-9a-f]{24}")))
                throw ApiError(400, "INVALID_REQUEST", "Invalid public credential identifier.");
            path = "/v1/keys/" + opts.id;
            if (selected == "keys-revoke")
                method = "DELETE";
            else if (selected == "keys-rotate") {
                if (quiet)
                    throw ApiError(400, "INVALID_REQUEST",
                                   "Rotation requires visible one-time secret output.");
                method = "POST";
                path += "/rotate";
                body = {{"transition_seconds", opts.transition}};
            }
        } else if (selected == "discover" || selected == "filter" || selected == "evaluate") {
            method = "POST";
            path = "/v1/" +
                   std::string(selected == "discover" ? "discovery"
                               : selected == "filter" ? "filtering"
                                                      : "evaluation") +
                   "/jobs";
            if (opts.data.empty()) {
                if (selected != "filter")
                    body["objective"] = opts.objective;
                if (selected != "filter")
                    body["model_id"] = opts.model;
                if (selected != "discover")
                    body["dataset_id"] = opts.dataset;
                if (selected != "evaluate")
                    body["modality"] = opts.modality;
                if (selected == "discover")
                    body["target_samples"] = opts.samples;
            }
        } else if (selected == "datasets-list")
            path = "/v1/datasets";
        else if (selected == "datasets-inspect" || selected == "datasets-export" ||
                 selected == "models-inspect") {
            if (!std::regex_match(opts.id, std::regex("[A-Za-z0-9_-]{1,128}")))
                throw ApiError(400, "INVALID_REQUEST", "Invalid resource identifier.");
            path = std::string(selected == "models-inspect" ? "/v1/models/" : "/v1/datasets/") + opts.id;
            if (selected == "datasets-export")
                path += "/manifest";
        } else if (selected == "models-register") {
            method = "POST";
            path = "/v1/models";
        } else if (selected == "feedback") {
            method = "POST";
            path = "/v1/feedback";
        }
        for (const auto &route : routes())
            if (route.method == method && route.path == path && method == "POST")
                validate_request(route, body);
        if (verbose)
            std::cerr << method << ' ' << path << " via local gateway (credential redacted)\n";
        auto response = client.request(method, path, body);
        if (selected == "doctor")
            response.body["configuration"] = config_json();
        output(response.body, response.status >= 400);
        return exit_for(response.status);
    } catch (const ApiError &e) {
        output(error(e.code, e.what(), ""), true);
        return exit_for(e.status);
    } catch (const std::exception &) {
        output(error("CLIENT_ERROR", "Client operation failed. Check configuration and input.", ""), true);
        return 1;
    }
}
