#include "client.hpp"
#include <chrono>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <httplib.h>
#include <regex>
#ifdef __APPLE__
#include <Security/Security.h>
#endif
namespace athena {
static std::filesystem::path config_path() {
    if (auto p = std::getenv("ATHENA_CONFIG"))
        return p;
    return std::filesystem::path(std::getenv("HOME") ? std::getenv("HOME") : ".") /
           ".config/athena/client.json";
}
void Client::validate_endpoint(const std::string &endpoint) {
    if (!std::regex_match(endpoint, std::regex(R"(http://127\.0\.0\.1:[0-9]{1,5})")))
        throw ApiError(400, "INVALID_ENDPOINT", "Only http://127.0.0.1:<port> is supported.");
    auto port = std::stoi(endpoint.substr(endpoint.rfind(':') + 1));
    if (port < 1 || port > 65535)
        throw ApiError(400, "INVALID_ENDPOINT", "Invalid port.");
}
ClientConfig load_config() {
    ClientConfig c;
    auto path = config_path();
    if (std::filesystem::exists(path)) {
        std::ifstream in(path);
        auto j = Json::parse(in);
        c.endpoint = j.value("endpoint", c.endpoint);
        c.project = j.value("project", c.project);
        c.environment = j.value("environment", c.environment);
        c.timeout = j.value("timeout", 10);
    }
    if (auto p = std::getenv("ATHENA_BASE_URL"))
        c.endpoint = p;
    if (auto p = std::getenv("ATHENA_PROJECT"))
        c.project = p;
    if (auto p = std::getenv("ATHENA_ENVIRONMENT"))
        c.environment = p;
    Client::validate_endpoint(c.endpoint);
    if (c.timeout < 1 || c.timeout > 60)
        throw ApiError(400, "INVALID_CONFIG", "Timeout must be 1–60 seconds.");
    return c;
}
void save_config(const ClientConfig &c) {
    Client::validate_endpoint(c.endpoint);
    if (c.environment != "test" && c.environment != "live")
        throw ApiError(400, "INVALID_CONFIG", "Environment must be test or live.");
    if (!std::regex_match(c.project, std::regex("[A-Za-z0-9_-]{1,64}")) || c.timeout < 1 || c.timeout > 60)
        throw ApiError(400, "INVALID_CONFIG", "Invalid project or timeout.");
    auto path = config_path();
    std::filesystem::create_directories(path.parent_path());
    auto tmp = path;
    tmp += ".tmp";
    {
        std::ofstream out(tmp);
        out << Json({{"endpoint", c.endpoint},
                     {"project", c.project},
                     {"environment", c.environment},
                     {"timeout", c.timeout}})
                   .dump(2);
        if (!out)
            throw std::runtime_error("Cannot write client configuration");
    }
    std::filesystem::rename(tmp, path);
}
#ifdef __APPLE__
namespace {
struct KeychainQuery {
    CFMutableDictionaryRef value = CFDictionaryCreateMutable(nullptr, 0, &kCFTypeDictionaryKeyCallBacks,
                                                             &kCFTypeDictionaryValueCallBacks);
    KeychainQuery() {
        if (!value)
            throw std::runtime_error("Keychain query allocation failed");
        CFDictionarySetValue(value, kSecClass, kSecClassGenericPassword);
        CFDictionarySetValue(value, kSecAttrService, CFSTR("ATHENA.local"));
        CFDictionarySetValue(value, kSecAttrAccount, CFSTR("api-token"));
    }
    ~KeychainQuery() {
        CFRelease(value);
    }
};
} // namespace
#endif
std::string client_credential() {
    if (auto p = std::getenv("ATHENA_API_KEY"))
        return p;
#ifdef __APPLE__
    KeychainQuery query;
    CFDictionarySetValue(query.value, kSecReturnData, kCFBooleanTrue);
    CFDictionarySetValue(query.value, kSecMatchLimit, kSecMatchLimitOne);
    CFTypeRef result = nullptr;
    auto code = SecItemCopyMatching(query.value, &result);
    if (code == errSecItemNotFound)
        return {};
    if (code != errSecSuccess)
        throw std::runtime_error("Keychain credential unavailable");
    if (!result || CFGetTypeID(result) != CFDataGetTypeID()) {
        if (result)
            CFRelease(result);
        throw std::runtime_error("Invalid Keychain credential");
    }
    auto data = static_cast<CFDataRef>(result);
    std::string token(reinterpret_cast<const char *>(CFDataGetBytePtr(data)), CFDataGetLength(data));
    CFRelease(result);
    return token;
#else
    return {};
#endif
}
void store_client_credential(const std::string &token) {
#ifdef __APPLE__
    KeychainQuery query;
    auto data = CFDataCreate(nullptr, reinterpret_cast<const UInt8 *>(token.data()),
                             static_cast<CFIndex>(token.size()));
    if (!data)
        throw std::runtime_error("Keychain credential allocation failed");
    const void *keys[] = {kSecValueData};
    const void *values[] = {data};
    auto attributes = CFDictionaryCreate(nullptr, keys, values, 1, &kCFTypeDictionaryKeyCallBacks,
                                         &kCFTypeDictionaryValueCallBacks);
    if (!attributes) {
        CFRelease(data);
        throw std::runtime_error("Keychain credential allocation failed");
    }
    auto code = SecItemUpdate(query.value, attributes);
    if (code == errSecItemNotFound) {
        CFDictionarySetValue(query.value, kSecValueData, data);
        code = SecItemAdd(query.value, nullptr);
    }
    CFRelease(attributes);
    CFRelease(data);
    if (code != errSecSuccess)
        throw std::runtime_error("Keychain write failed; no plaintext fallback");
#else
    (void)token;
    throw std::runtime_error("Secure login storage is only implemented for macOS. Use ATHENA_API_KEY.");
#endif
}
void forget_client_credential() {
#ifdef __APPLE__
    KeychainQuery query;
    auto code = SecItemDelete(query.value);
    if (code != errSecSuccess && code != errSecItemNotFound)
        throw std::runtime_error("Keychain delete failed");
#else
    throw std::runtime_error("Secure login storage is only implemented for macOS.");
#endif
}
Response Client::request(const std::string &method, const std::string &path, const Json &body) const {
    validate_endpoint(config_.endpoint);
    if (path.rfind("/v1/", 0) != 0 && path != "/health")
        throw ApiError(400, "INVALID_PATH", "Unsupported API path.");
    if (path.find_first_of("?#\r\n") != std::string::npos)
        throw ApiError(400, "INVALID_PATH", "Query strings and fragments are unsupported.");
    httplib::Client http(config_.endpoint);
    http.set_connection_timeout(config_.timeout);
    http.set_read_timeout(config_.timeout);
    http.set_write_timeout(config_.timeout);
    http.set_follow_location(false);
    http.set_max_timeout(std::chrono::milliseconds(config_.timeout * 1000));
    httplib::Headers headers = {{"X-Athena-Project", config_.project},
                                {"X-Athena-Environment", config_.environment}};
    auto token = token_ ? *token_ : client_credential();
    if (token.find_first_of("\r\n") != std::string::npos)
        throw ApiError(401, "INVALID_CREDENTIAL", "Invalid credential format.");
    if (!token.empty())
        headers.emplace("Authorization", "Bearer " + token);
    auto start = std::chrono::steady_clock::now();
    httplib::Result result;
    if (method == "GET")
        result = http.Get(path, headers);
    else if (method == "POST")
        result = http.Post(path, headers, body.dump(), "application/json");
    else if (method == "DELETE")
        result = http.Delete(path, headers);
    else
        throw ApiError(400, "INVALID_METHOD", "Unsupported HTTP method.");
    auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - start)
                  .count();
    if (!result)
        return {503, error("GATEWAY_UNAVAILABLE", "Cannot reach the local gateway.", ""), ms};
    auto parsed = Json::parse(result->body, nullptr, false);
    if (parsed.is_discarded())
        parsed = error("INVALID_GATEWAY_RESPONSE", "Gateway did not return JSON.", "");
    return {result->status, parsed, ms};
}
} // namespace athena
