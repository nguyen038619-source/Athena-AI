#include "contracts.hpp"
#include <set>
namespace athena {
Json parse_payload(const std::string &input) {
    if (input.size() > 65536)
        throw ApiError(413, "REQUEST_TOO_LARGE", "Request exceeds 64 KiB.");
    std::vector<std::set<std::string>> keys;
    auto callback = [&](int depth, Json::parse_event_t event, Json &parsed) {
        if (depth > 16)
            throw ApiError(400, "INVALID_REQUEST", "JSON nesting exceeds 16 levels.");
        if (event == Json::parse_event_t::object_start)
            keys.emplace_back();
        else if (event == Json::parse_event_t::object_end)
            keys.pop_back();
        else if (event == Json::parse_event_t::key && !keys.back().insert(parsed.get<std::string>()).second)
            throw ApiError(400, "INVALID_REQUEST", "Duplicate JSON object keys are not allowed.");
        return true;
    };
    auto value = Json::parse(input, callback, false);
    if (value.is_discarded() || !value.is_object())
        throw ApiError(400, "INVALID_REQUEST", "Expected a valid JSON object.");
    return value;
}
const std::vector<Route> &routes() {
    static const std::vector<Route> value = {
        {"POST", "/v1/conversation/messages", "data:discover", "conversation", {"message"}},
        {"POST",
         "/v1/discovery/jobs",
         "data:discover",
         "data_discovery",
         {"objective", "model_id", "modality", "target_samples"}},
        {"POST", "/v1/filtering/jobs", "data:filter", "data_filtering", {"dataset_id", "modality"}},
        {"POST",
         "/v1/evaluation/jobs",
         "data:evaluate",
         "data_evaluation",
         {"dataset_id", "model_id", "objective"}},
        {"GET", "/v1/jobs/{id}", "jobs:read", "jobs", {}},
        {"POST", "/v1/jobs/{id}/cancel", "jobs:cancel", "jobs", {}},
        {"GET", "/v1/datasets", "data:read", "datasets", {}},
        {"GET", "/v1/datasets/{id}", "data:read", "datasets", {}},
        {"GET", "/v1/datasets/{id}/manifest", "data:export", "datasets", {}},
        {"POST", "/v1/models", "models:write", "models", {"model_id"}},
        {"GET", "/v1/models/{id}", "models:read", "models", {}},
        {"POST",
         "/v1/feedback",
         "feedback:write",
         "impression",
         {"job_id", "model_id", "evaluation_id", "metric", "baseline", "candidate", "training_protocol_id"}}};
    return value;
}
std::vector<std::string> all_scopes() {
    return {"data:discover", "data:filter", "data:evaluate", "data:read",      "data:export", "jobs:read",
            "jobs:cancel",   "models:read", "models:write",  "feedback:write", "system:read", "keys:manage",
            "lab:read", "lab:operate", "lab:approve", "lab:promote"};
}
void validate_request(const Route &route, const Json &value) {
    if (!value.is_object())
        throw ApiError(400, "INVALID_REQUEST", "Expected a JSON object.");
    if (route.module == "conversation") {
        for (auto it = value.begin(); it != value.end(); ++it)
            if (it.key() != "message" && it.key() != "history")
                throw ApiError(400, "INVALID_REQUEST", "Unknown conversation field.");
        if (!value.contains("message") || !value["message"].is_string() ||
            value["message"].get_ref<const std::string &>().empty() ||
            value["message"].get_ref<const std::string &>().size() > 8192)
            throw ApiError(400, "INVALID_REQUEST", "A message of 1-8192 bytes is required.");
        if (value.contains("history")) {
            if (!value["history"].is_array() || value["history"].size() > 6)
                throw ApiError(400, "INVALID_REQUEST",
                               "Conversation history must contain at most six messages.");
            for (const auto &turn : value["history"])
                if (!turn.is_object() || turn.size() != 2 || !turn.contains("role") ||
                    !turn.contains("content") || !turn["role"].is_string() ||
                    (turn["role"] != "user" && turn["role"] != "assistant") || !turn["content"].is_string() ||
                    turn["content"].get_ref<const std::string &>().empty() ||
                    turn["content"].get_ref<const std::string &>().size() > 8192)
                    throw ApiError(400, "INVALID_REQUEST", "Invalid conversation history message.");
        }
        return;
    }
    std::set<std::string> allowed;
    if (route.module == "data_discovery")
        allowed = {"objective",    "model_id", "modality",          "target_samples", "architecture",
                   "capabilities", "sources",  "existing_datasets", "constraints",    "output_format"};
    else if (route.module == "data_filtering")
        allowed = {"dataset_id", "modality",       "schema_requirements", "duplicates",   "missing_values",
                   "labels",     "license_policy", "quality_constraints", "output_format"};
    else if (route.module == "data_evaluation")
        allowed = {"dataset_id", "model_id", "objective", "evaluation"};
    else if (route.module == "models")
        allowed = {"model_id", "architecture", "metadata"};
    else if (route.module == "impression")
        allowed = {"job_id",   "model_id",  "evaluation_id",        "metric",
                   "baseline", "candidate", "training_protocol_id", "metadata"};
    for (const auto &key : route.required) {
        if (!value.contains(key))
            throw ApiError(400, "INVALID_REQUEST", "Missing required field: " + key);
    }
    for (auto it = value.begin(); it != value.end(); ++it) {
        if (!allowed.contains(it.key()))
            throw ApiError(400, "INVALID_REQUEST", "Unknown request field.");
        const auto &key = it.key();
        const auto &item = it.value();
        if (key == "target_samples") {
            if (!item.is_number_integer() || item.get<long long>() < 1 || item.get<long long>() > 1000000000)
                throw ApiError(400, "INVALID_REQUEST",
                               "target_samples must be an integer in [1, 1000000000].");
        } else if (key == "baseline" || key == "candidate") {
            if (!item.is_number())
                throw ApiError(400, "INVALID_REQUEST", "Feedback metrics must be numeric.");
        } else if (key == "evaluation" || key == "constraints" || key == "metadata") {
            if (!item.is_object())
                throw ApiError(400, "INVALID_REQUEST", "Expected an object configuration.");
            if (key == "evaluation")
                for (auto ev = item.begin(); ev != item.end(); ++ev)
                    if ((ev.key() != "integrity" && ev.key() != "relevance" &&
                         ev.key() != "training_utility") ||
                        !ev.value().is_boolean())
                        throw ApiError(400, "INVALID_REQUEST", "Invalid evaluation option.");
            if (key == "constraints")
                for (auto c = item.begin(); c != item.end(); ++c) {
                    if (c.key() == "max_download_bytes") {
                        if (!c.value().is_number_integer() || c.value().get<double>() < 0 ||
                            c.value().get<double>() > 1e15)
                            throw ApiError(400, "INVALID_REQUEST",
                                           "Budget must be an integer in [0, 1000000000000000].");
                    } else if (c.key() == "license_policy") {
                        if (!c.value().is_string() || c.value().get<std::string>().empty())
                            throw ApiError(400, "INVALID_REQUEST",
                                           "License policy must be a nonempty string.");
                    } else if (c.key() == "require_labels") {
                        if (!c.value().is_boolean())
                            throw ApiError(400, "INVALID_REQUEST", "require_labels must be boolean.");
                    } else
                        throw ApiError(400, "INVALID_REQUEST", "Unknown constraint.");
                }
        } else if (!item.is_string() || item.get_ref<const std::string &>().empty() ||
                   item.get_ref<const std::string &>().size() > 8192)
            throw ApiError(400, "INVALID_REQUEST", "Text fields must be nonempty and at most 8192 bytes.");
    }
    if (value.contains("modality")) {
        auto m = value["modality"].get<std::string>();
        if (m != "image" && m != "text" && m != "audio" && m != "video" && m != "tabular" &&
            m != "multimodal")
            throw ApiError(400, "INVALID_REQUEST", "Unsupported modality.");
    }
}
} // namespace athena
