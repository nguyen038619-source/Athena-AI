#include "gateway.hpp"
#include "training_lab.hpp"
#include <chrono>
#include <regex>
namespace athena {
static bool matches(const std::string &pattern, const std::string &path) {
    auto pos = pattern.find("{id}");
    if (pos == std::string::npos)
        return pattern == path;
    return std::regex_match(
        path, std::regex(pattern.substr(0, pos) + "[A-Za-z0-9_-]{1,128}" + pattern.substr(pos + 4)));
}
static void require_scope(const Identity &identity, const std::string &scope) {
    if (!identity.scopes.contains(scope))
        throw ApiError(403, "INSUFFICIENT_PERMISSION", "Required scope: " + scope);
}
Response Gateway::handle(const GatewayRequest &request) {
    auto start = std::chrono::steady_clock::now();
    auto id = "req_" + random_hex(12);
    Response response;
    requests_++;
    try {
        response = route(request, id);
    } catch (const ApiError &e) {
        response = {e.status, error(e.code, e.what(), id)};
    } catch (const std::exception &) {
        response = {500, error("INTERNAL_GATEWAY_ERROR", "Gateway operation failed.", id)};
    }
    response.body["request_id"] = id;
    response.duration_ms =
        std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - start)
            .count();
    // Keep only sanitized method/category/status, never bodies, headers or raw paths.
    {
        std::lock_guard lock(history_mutex_);
        std::string category = request.path.rfind("/v1/keys", 0) == 0     ? "credentials"
                               : request.path.rfind("/v1/system", 0) == 0 ? "system"
                                                                          : "api";
        history_.push_back({{"method", request.method},
                            {"category", category},
                            {"status", response.status},
                            {"duration_ms", response.duration_ms},
                            {"request_id", id}});
        if (history_.size() > 50)
            history_.erase(history_.begin());
    }
    return response;
}
Response Gateway::route(const GatewayRequest &request, const std::string &id) {
    if (request.body.size() > 65536)
        throw ApiError(413, "REQUEST_TOO_LARGE", "Request exceeds 64 KiB.");
    if (request.method == "GET" && request.path == "/health")
        return {200, {{"status", "ok"}, {"service", "athena-gateway"}, {"version", "0.1.0"}}};
    if (request.authorization.rfind("Bearer ", 0) != 0 || request.authorization.size() > 256)
        throw ApiError(401, "INVALID_CREDENTIAL", "A valid bearer credential is required.");
    if ((!request.project.empty() && request.project != project_) ||
        (!request.environment.empty() && request.environment != environment_))
        throw ApiError(403, "CONTEXT_MISMATCH", "Project or environment does not match this gateway.");
    auto identity = keys_.authenticate(request.authorization.substr(7), project_, environment_);
    Json body = Json::object();
    if (request.method == "POST") {
        if (request.content_type != "application/json" &&
            request.content_type != "application/json; charset=utf-8")
            throw ApiError(400, "INVALID_CONTENT_TYPE", "Expected application/json.");
        body = parse_payload(request.body);
    }
    if (request.method == "GET" && request.path == "/v1/auth/status")
        return {200,
                {{"id", identity.id},
                 {"project", identity.project},
                 {"environment", identity.environment},
                 {"scopes", identity.scopes},
                 {"administrator", identity.administrator},
                 {"expires_at", identity.expires_at}}};
    if (request.path.rfind("/v1/training-lab", 0) == 0) {
        if (request.method != "GET" && request.method != "POST")
            throw ApiError(405, "METHOD_NOT_ALLOWED", "Training Lab supports GET and POST.");
        require_scope(identity, request.method == "GET" || request.path.rfind("/v1/training-lab/knowledge/", 0) == 0
                                    ? "lab:read" : "lab:operate");
        // Controller weight updates and one-shot sealed tests need the owner's approval permission.
        const bool controller_start = request.path.rfind("/v1/training-lab/controller/", 0) == 0 &&
                                      request.path.ends_with("/start");
        if (request.path.ends_with("/approve") || request.path.ends_with("/final-evaluate") || controller_start)
            require_scope(identity, "lab:approve");
        if (request.path.ends_with("/promote")) require_scope(identity, "lab:promote");
        if (request.method == "POST" && request.path == "/v1/training-lab/models")
            require_scope(identity, "models:write");
        if (!std::regex_match(request.path, std::regex("/v1/training-lab/[A-Za-z0-9_/-]{1,256}")))
            throw ApiError(400, "INVALID_REQUEST", "Invalid Training Lab resource path.");
        return training_lab_request(request.method, request.path, body);
    }
    if (request.method == "GET" &&
        (request.path == "/v1/system/status" || request.path == "/v1/system/capabilities")) {
        require_scope(identity, "system:read");
        Json modules = {{"nnm", "research_pending"},        {"impression", "not_connected_to_legacy_api"},
                        {"skill_gap", "not_connected_to_legacy_api"},  {"exploration", "research_pending"},
                        {"data_discovery", "unavailable"},  {"data_filtering", "unavailable"},
                        {"data_evaluation", "unavailable"}, {"conversation", "unavailable"}};
        Json result = {{"gateway", "available"},
                       {"project", project_},
                       {"environment", environment_},
                       {"backend", "unavailable"},
                       {"modules", modules}};
        auto lab = training_lab_request("GET", "/v1/training-lab/status", Json::object());
        if (lab.status == 200) {
            result["training_lab"] = lab.body;
            result["modules"]["training_lab"] = "available";
            result["modules"]["impression"] = "statistical_lab_adapter";
            result["modules"]["skill_gap"] = "statistical_lab_adapter";
            result["modules"]["controller"] = lab.body.value("teacher", "not_available");
        } else {
            result["training_lab"] = {{"status", "unavailable"}};
            result["modules"]["training_lab"] = "unavailable";
            result["modules"]["controller"] = "not_available";
        }
        if (request.path == "/v1/system/status") {
            result["request_count"] = requests_.load();
            std::lock_guard lock(history_mutex_);
            result["request_history"] = history_;
        }
        return {200, result};
    }
    if (request.path == "/v1/keys" ||
        std::regex_match(request.path, std::regex("/v1/keys/[0-9a-f]{24}(/rotate)?"))) {
        require_scope(identity, "keys:manage");
        if (!identity.administrator)
            throw ApiError(403, "ADMIN_REQUIRED",
                           "Credential management requires a separate administrative identity.");
        if (request.path == "/v1/keys") {
            if (request.method == "GET")
                return {200, {{"keys", keys_.list(identity)}}};
            if (request.method == "POST")
                return {201, keys_.create(identity, body)};
        } else {
            auto key_id = request.path.substr(9, 24);
            if (request.method == "GET" && request.path.size() == 33)
                return {200, keys_.inspect(identity, key_id)};
            if (request.method == "DELETE" && request.path.size() == 33) {
                keys_.revoke(identity, key_id);
                return {200, {{"id", key_id}, {"status", "revoked"}}};
            }
            if (request.method == "POST" && request.path.ends_with("/rotate")) {
                if (body.size() != 1 || !body.contains("transition_seconds") ||
                    !body["transition_seconds"].is_number_integer())
                    throw ApiError(400, "INVALID_REQUEST", "Specify transition_seconds as an integer.");
                return {201, keys_.rotate(identity, key_id, body["transition_seconds"].get<long long>())};
            }
        }
    }
    for (const auto &route : routes())
        if (route.method == request.method && matches(route.path, request.path)) {
            require_scope(identity, route.scope);
            if (request.method == "POST")
                validate_request(route, body);
            if (route.module == "conversation")
                return backend_.converse({body});
            if (route.module == "data_discovery")
                return backend_.discover({body});
            if (route.module == "data_filtering")
                return backend_.filter({body});
            if (route.module == "data_evaluation")
                return backend_.evaluate({body});
            if (route.module == "impression")
                return backend_.submitFeedback({body});
            return backend_.resource(route, request.path);
        }
    return {404, error("RESOURCE_NOT_FOUND", "No matching API resource.", id)};
}
} // namespace athena
