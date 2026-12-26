#pragma once
#include "communication/contracts/contracts.hpp"
#include <cstdlib>
#include <httplib.h>
#include <regex>

namespace athena {
// This address is operator configured, never supplied by a request or model.
inline Response training_lab_request(const std::string &method, const std::string &path, const Json &body) {
    const char *port = std::getenv("ATHENA_LAB_PORT");
    const char *token = std::getenv("ATHENA_LAB_TOKEN");
    if (!port || !token || std::string(token).size() < 32 ||
        !std::regex_match(port, std::regex("[0-9]{4,5}")))
        return {503, error("TRAINING_LAB_UNAVAILABLE", "Start the local Training Lab supervisor.", "")};
    int numeric_port = std::stoi(port);
    if (numeric_port < 1024 || numeric_port > 65535)
        return {503, error("TRAINING_LAB_UNAVAILABLE", "Invalid local supervisor port.", "")};
    httplib::Client client("127.0.0.1", numeric_port);
    client.set_connection_timeout(2);
    client.set_read_timeout(55);
    client.set_write_timeout(5);
    httplib::Headers headers = {{"Authorization", std::string("Bearer ") + token}};
    auto result = method == "GET" ? client.Get(path, headers)
                                   : client.Post(path, headers, body.dump(), "application/json");
    if (!result)
        return {503, error("TRAINING_LAB_UNAVAILABLE", "Local supervisor did not respond.", "")};
    auto parsed = Json::parse(result->body, nullptr, false);
    if (parsed.is_discarded() || !parsed.is_object())
        return {502, error("TRAINING_LAB_PROTOCOL_ERROR", "Invalid supervisor response.", "")};
    return {result->status, std::move(parsed)};
}
} // namespace athena
