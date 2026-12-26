#pragma once
#include <nlohmann/json.hpp>
#include <optional>
#include <string>
#include <vector>
namespace athena {
using Json = nlohmann::json;
struct Response {
    int status = 200;
    Json body = Json::object();
    long duration_ms = 0;
};
struct ApiError : std::runtime_error {
    int status;
    std::string code;
    ApiError(int s, std::string c, std::string m) : std::runtime_error(m), status(s), code(std::move(c)) {}
};
inline Json error(std::string code, std::string message, std::string request_id, std::string module = "") {
    Json value = {{"error", {{"code", code}, {"message", message}}}, {"request_id", request_id}};
    if (!module.empty())
        value["error"]["module"] = module;
    return value;
}
struct DiscoveryRequest {
    Json fields;
};
struct FilteringRequest {
    Json fields;
};
struct EvaluationRequest {
    Json fields;
};
struct FeedbackRequest {
    Json fields;
};
struct ConversationRequest {
    Json fields;
};
struct Route {
    std::string method, path, scope, module;
    std::vector<std::string> required;
};
const std::vector<Route> &routes();
void validate_request(const Route &, const Json &);
Json parse_payload(const std::string &);
std::vector<std::string> all_scopes();
} // namespace athena
