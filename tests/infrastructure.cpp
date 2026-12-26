#include "gateway/server/gateway.hpp"
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#ifndef _WIN32
#include <sys/stat.h>
#endif
using namespace athena;
static int assertions = 0;
void check(bool value, const char *message) {
    ++assertions;
    if (!value)
        throw std::runtime_error(message);
}
void fails(int status, const std::function<void()> &fn) {
    bool failed = false;
    try {
        fn();
    } catch (const ApiError &e) {
        failed = e.status == status;
    }
    check(failed, "Expected structured API rejection");
}
int main() {
    auto path = std::filesystem::temp_directory_path() / ("athena-test-" + random_hex(8));
    try {
        long long now = 1800000000;
        std::vector<std::string> tokens;
        {
            KeyForge keys(path, [&] { return now; });
            auto admin_result = keys.bootstrap("local", "test");
            auto admin_token = admin_result["secret"].get<std::string>();
            tokens.push_back(admin_token);
            auto admin = keys.authenticate(admin_token, "local", "test");
            fails(409, [&] { keys.bootstrap("local", "test"); });
            auto spec = [&](std::vector<std::string> scopes = {"system:read", "data:evaluate"},
                            long long expiry = 0) {
                return Json{{"name", "Test pipeline"},
                            {"project", "local"},
                            {"environment", "test"},
                            {"scopes", scopes},
                            {"expires_at", expiry ? expiry : now + 10000},
                            {"usage_limit", 0}};
            };
            std::set<std::string> ids;
            for (int i = 0; i < 100; ++i) {
                auto value = keys.create(admin, spec());
                check(ids.insert(value["id"]).second, "Credential identifier collision");
                tokens.push_back(value["secret"]);
                check(value["secret"].get<std::string>().size() == 98, "Token must have a 256-bit secret");
            }
            auto key = keys.create(admin, spec());
            auto token = key["secret"].get<std::string>(), id = key["id"].get<std::string>();
            tokens.push_back(token);
            auto user = keys.authenticate(token, "local", "test");
            check(!user.administrator, "Data key became administrator");
            auto invalid = token;
            invalid.back() = invalid.back() == 'a' ? 'b' : 'a';
            fails(401, [&] { keys.authenticate(invalid, "local", "test"); });
            fails(403, [&] { keys.authenticate(token, "other", "test"); });
            fails(403, [&] { keys.authenticate(token, "local", "live"); });
            fails(403, [&] { keys.create(user, spec()); });
            fails(403, [&] { keys.create(admin, spec({"keys:manage"})); });
            auto wrong = spec();
            wrong["project"] = "other";
            fails(403, [&] { keys.create(admin, wrong); });
            wrong = spec();
            wrong["environment"] = "live";
            fails(403, [&] { keys.create(admin, wrong); });
            wrong = spec();
            wrong["expires_at"] = now - 1;
            fails(400, [&] { keys.create(admin, wrong); });
            auto expired = keys.create(admin, spec({"system:read"}, now + 1));
            now += 2;
            fails(401, [&] { keys.authenticate(expired["secret"], "local", "test"); });
            keys.revoke(admin, id);
            fails(401, [&] { keys.authenticate(token, "local", "test"); });
            auto prior = keys.create(admin, spec());
            auto replacement = keys.rotate(admin, prior["id"], 0);
            tokens.push_back(prior["secret"]);
            tokens.push_back(replacement["secret"]);
            fails(401, [&] { keys.authenticate(prior["secret"], "local", "test"); });
            check(!keys.authenticate(replacement["secret"], "local", "test").id.empty(),
                  "Replacement authentication failed");
            auto overlap = keys.create(admin, spec());
            auto next = keys.rotate(admin, overlap["id"], 30);
            keys.authenticate(overlap["secret"], "local", "test");
            keys.authenticate(next["secret"], "local", "test");
            now += 31;
            fails(401, [&] { keys.authenticate(overlap["secret"], "local", "test"); });
            auto limited = spec();
            limited["usage_limit"] = 1;
            auto cap = keys.create(admin, limited);
            keys.authenticate(cap["secret"], "local", "test");
            fails(429, [&] { keys.authenticate(cap["secret"], "local", "test"); });
            auto rate = keys.create(admin, spec());
            for (int i = 0; i < 60; ++i)
                keys.authenticate(rate["secret"], "local", "test");
            fails(429, [&] { keys.authenticate(rate["secret"], "local", "test"); });
            now += 60;
            keys.authenticate(rate["secret"], "local", "test");
            auto list = keys.list(admin);
            check(!list.empty(), "No credential metadata");
            for (const auto &v : list) {
                check(!v.contains("secret") && !v.contains("verifier"),
                      "Secret material exposed in inventory");
            }
            UnavailableBackend backend;
            Gateway gateway(keys, backend);
            auto api = keys.create(admin, spec());
            std::string auth = "Bearer " + api["secret"].get<std::string>();
            auto request = [&](std::string method, std::string path, std::string data = "",
                               std::string credential = "") {
                return gateway.handle({method, path, credential.empty() ? auth : credential, "local", "test",
                                       "application/json", data});
            };
            check(request("GET", "/health").status == 200, "Health failure");
            check(request("GET", "/v1/system/status").status == 200, "System status failure");
            auto result =
                request("POST", "/v1/evaluation/jobs",
                        R"({"dataset_id":"sample","model_id":"model","objective":"classification"})");
            check(result.status == 501, "Backend must be unavailable");
            check(result.body["error"]["module"] == "data_evaluation", "Missing module context");
            check(result.body.contains("request_id"), "Missing request ID");
            check(request("POST", "/v1/evaluation/jobs", "{}").status == 400, "Missing fields accepted");
            check(request("POST", "/v1/evaluation/jobs",
                          R"({"dataset_id":"d","model_id":"m","objective":"o","evaluation":{"integrity":0}})")
                          .status == 400,
                  "Wrong evaluation type accepted");
            check(request("GET", "/v1/datasets").status == 403, "Missing scope not enforced");
            check(request("GET", "/v1/keys").status == 403, "User can manage credentials");
            check(request("GET", "/v1/system/status", "", "Bearer invalid").status == 401,
                  "Invalid token accepted");
            check(request("POST", "/v1/evaluation/jobs", std::string(65537, 'x')).status == 413,
                  "Body size not enforced");
            check(request("GET", "/unknown").status == 404, "Unknown route accepted");
            fails(400, [] { parse_payload(R"({"objective":"a","objective":"b"})"); });
            fails(400, [] { parse_payload(std::string(30, '[') + "0" + std::string(30, ']')); });
            auto admin_new = keys.rotate(admin, admin.id, 0);
            fails(401, [&] { keys.authenticate(admin_token, "local", "test"); });
            check(keys.authenticate(admin_new["secret"], "local", "test").administrator,
                  "Administrator rotation lost authority");
        }
        std::ifstream file(path / "credentials.db", std::ios::binary);
        std::string bytes(std::istreambuf_iterator<char>(file), {});
        for (const auto &token : tokens) {
            check(bytes.find(token) == std::string::npos, "Plaintext token persisted");
            check(bytes.find(token.substr(token.size() - 64)) == std::string::npos,
                  "Plaintext secret persisted");
        }
#ifndef _WIN32
        struct stat s{};
        stat((path / "credentials.db").c_str(), &s);
        check((s.st_mode & 0077) == 0, "Database permissions are unsafe");
#endif
        std::filesystem::remove_all(path);
        std::cout << "Passed " << assertions << " infrastructure assertions. Test credentials redacted.\n";
        return 0;
    } catch (const std::exception &e) {
        std::filesystem::remove_all(path);
        std::cerr << "Infrastructure test failure: " << e.what() << '\n';
        return 1;
    }
}
