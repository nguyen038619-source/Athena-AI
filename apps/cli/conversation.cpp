#include "conversation.hpp"
#include <cstdlib>
#include <filesystem>
#include <iostream>
#ifdef _WIN32
#include <io.h>
#else
#include <unistd.h>
#endif
namespace athena {
bool interactive_terminal() {
#ifdef _WIN32
    return _isatty(_fileno(stdin)) && _isatty(_fileno(stdout));
#else
    return isatty(STDIN_FILENO) && isatty(STDOUT_FILENO);
#endif
}
namespace {
// Backend text must not inject terminal control sequences or overwrite previous output.
std::string terminal_text(const std::string &input) {
    std::string value;
    for (unsigned char c : input)
        if (c >= 32 || c == '\n' || c == '\t')
            if (c != 127)
                value += static_cast<char>(c);
    return value;
}
void help() {
    std::cout << "Describe the training data you need in your own words.\n"
                 "Example: I need licensed images of industrial defects for my classifier.\n\n"
                 "/status  Gateway and research availability\n"
                 "/auth    Current authenticated identity\n"
                 "/setup   Installation, gateway and authentication guidance\n"
                 "/new     Clear in-memory conversation context\n"
                 "/help    Show these commands\n"
                 "/exit    Leave ATHENA (Ctrl-D also exits; Ctrl-C interrupts)\n\n";
}
} // namespace
int run_conversation(const ClientConfig &config, bool no_color) {
    const auto term = std::getenv("TERM");
    const bool color = !no_color && !std::getenv("NO_COLOR") && term && std::string(term) != "dumb";
    const std::string accent = color ? "\033[38;5;151m" : "", dim = color ? "\033[90m" : "",
                      reset = color ? "\033[0m" : "";
    Client client(config);
    Json history = Json::array();
    auto say = [&](const std::string &message) {
        std::cout << accent << "ATHENA" << reset << " > " << terminal_text(message) << "\n\n";
    };
    auto request = [&](const std::string &method, const std::string &path,
                       const Json &body = Json::object()) {
        try {
            return client.request(method, path, body);
        } catch (const ApiError &e) {
            return Response{e.status, error(e.code, e.what(), "")};
        } catch (...) {
            return Response{503, error("CLIENT_ERROR", "Unable to complete the local gateway request.", "")};
        }
    };
    auto show_error = [&](const Response &response) {
        if (response.status == 501)
            say("Your request reached ATHENA, but the conversational research backend is not connected. No "
                "data was searched, evaluated or downloaded.");
        else if (response.status == 401)
            say("Authentication is required. Use /setup for credential setup, then restart ATHENA after "
                "signing in.");
        else if (response.status == 403)
            say("This credential does not have permission for that request or context. Conversational intake "
                "requires data:discover.");
        else if (response.status == 503)
            say("The local gateway is unavailable. Use /setup to connect it.");
        else
            say(response.body.value("error", Json::object()).value("message", "Gateway request failed."));
        const auto id = response.body.value("request_id", "");
        if (!id.empty())
            std::cout << dim << "  HTTP " << response.status << " / " << terminal_text(id) << reset << "\n\n";
    };
    std::cout << '\n'
              << accent << "  A T H E N A" << reset << "  /  Training data workspace\n"
              << dim << "  " << terminal_text(config.project) << " / " << terminal_text(config.environment)
              << " / " << terminal_text(config.endpoint) << reset << "\n\n";
    const auto health = request("GET", "/health");
    if (health.status == 200)
        say("Connected to the local gateway. Describe the training data you need. Research capabilities "
            "remain unavailable until your backend is connected.");
    else
        say("Welcome. Describe the training data you need, or use /setup to connect your local gateway. The "
            "research backend is not connected yet.");
    std::cout << dim << "  /help for commands. Conversation context stays in memory; /new clears it.\n"
              << reset;
    std::string line;
    while (std::cout << "\n"
                     << accent << "You" << reset << " > " << std::flush,
           std::getline(std::cin, line)) {
        if (line.find_first_not_of(" \t\r") == std::string::npos)
            continue;
        if (line == "/exit" || line == "/quit")
            break;
        if (line == "/help") {
            help();
            continue;
        }
        if (line == "/new") {
            history = Json::array();
            say("Conversation context cleared.");
            continue;
        }
        if (line == "/setup") {
            std::cout << "ATHENA is installed. A separate local gateway supplies authenticated access.\n\n"
                         "1. Follow docs/status/IMPLEMENTATION_HANDOVER.md for first-run administrator bootstrap.\n"
                         "2. Start athena-gateway with the same project and environment as this session.\n"
                         "3. Supply ATHENA_API_KEY, or use athena auth login --token-stdin on macOS.\n"
                         "4. Run athena again. Use athena config set endpoint to change the local port.\n\n"
                         "Never paste credentials into this conversation. No package-manager release\n"
                         "has been published yet; current installation is from the source build.\n\n";
            continue;
        }
        if (line == "/status" || line == "/auth") {
            auto response = request("GET", line == "/status" ? "/v1/system/status" : "/v1/auth/status");
            if (response.status >= 400)
                show_error(response);
            else
                std::cout << terminal_text(response.body.dump(2)) << "\n";
            continue;
        }
        if (line.front() == '/') {
            say("Unknown session command. Use /help to see available commands.");
            continue;
        }
        if (line.size() > 8192) {
            say("Please keep each message within 8192 bytes.");
            continue;
        }
        Json payload = {{"message", line}, {"history", history}};
        while (payload.dump().size() > 65536 && !history.empty()) {
            history.erase(history.begin());
            payload["history"] = history;
        }
        auto response = request("POST", "/v1/conversation/messages", payload);
        history.push_back({{"role", "user"}, {"content", line}});
        if (response.status >= 400)
            show_error(response);
        else if (response.body.contains("message") && response.body["message"].is_string()) {
            auto message = response.body["message"].get<std::string>();
            if (message.empty() || message.size() > 8192)
                say("The backend returned an invalid conversational response.");
            else {
                say(message);
                history.push_back({{"role", "assistant"}, {"content", message}});
            }
        } else
            say("The backend did not return a conversational message.");
        while (history.size() > 6)
            history.erase(history.begin());
    }
    std::cout << "\nATHENA session closed.\n";
    return 0;
}
} // namespace athena
