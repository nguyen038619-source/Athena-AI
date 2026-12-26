#include "keyforge.hpp"
#include <array>
#include <ctime>
#include <fstream>
#include <openssl/crypto.h>
#include <openssl/evp.h>
#include <openssl/rand.h>
#include <regex>
#ifndef _WIN32
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#endif
namespace athena {
namespace {
std::string hex(const unsigned char *value, size_t length) {
    constexpr char chars[] = "0123456789abcdef";
    std::string out(length * 2, '0');
    for (size_t i = 0; i < length; ++i) {
        out[2 * i] = chars[value[i] >> 4];
        out[2 * i + 1] = chars[value[i] & 15];
    }
    return out;
}
struct Statement {
    sqlite3_stmt *value{};
    Statement(sqlite3 *db, const char *sql) {
        if (sqlite3_prepare_v2(db, sql, -1, &value, nullptr) != SQLITE_OK)
            throw std::runtime_error("Credential store query failed");
    }
    ~Statement() {
        sqlite3_finalize(value);
    }
    void text(int i, const std::string &value_) {
        if (sqlite3_bind_text(value, i, value_.data(), static_cast<int>(value_.size()), SQLITE_TRANSIENT) !=
            SQLITE_OK)
            throw std::runtime_error("Credential binding failed");
    }
    void integer(int i, long long v) {
        if (sqlite3_bind_int64(value, i, v) != SQLITE_OK)
            throw std::runtime_error("Credential binding failed");
    }
    bool step() {
        auto code = sqlite3_step(value);
        if (code == SQLITE_ROW)
            return true;
        if (code == SQLITE_DONE)
            return false;
        throw std::runtime_error("Credential store operation failed");
    }
    std::string text(int i) const {
        auto p = sqlite3_column_text(value, i);
        return p ? reinterpret_cast<const char *>(p) : "";
    }
    long long integer(int i) const {
        return sqlite3_column_int64(value, i);
    }
};
#ifndef _WIN32
void check_private(const std::filesystem::path &path, bool directory) {
    struct stat s{};
    if (lstat(path.c_str(), &s) != 0 || s.st_uid != getuid() || (s.st_mode & 0077) != 0 ||
        (directory ? !S_ISDIR(s.st_mode) : !S_ISREG(s.st_mode)))
        throw std::runtime_error("State must be owner-only and must not be a symlink");
}
void write_private(const std::filesystem::path &path, const std::string &bytes) {
    int fd = open(path.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600);
    if (fd < 0)
        throw std::runtime_error("Cannot create private state");
    size_t position = 0;
    while (position < bytes.size()) {
        auto n = write(fd, bytes.data() + position, bytes.size() - position);
        if (n <= 0) {
            close(fd);
            throw std::runtime_error("Cannot write private state");
        }
        position += n;
    }
    if (fsync(fd) != 0) {
        close(fd);
        throw std::runtime_error("Cannot sync private state");
    }
    close(fd);
}
#endif
} // namespace
std::string random_hex(size_t bytes) {
    std::vector<unsigned char> value(bytes);
    if (bytes > 1024 || RAND_bytes(value.data(), static_cast<int>(bytes)) != 1)
        throw std::runtime_error("Secure random generator failed");
    return hex(value.data(), value.size());
}
KeyForge::KeyForge(std::filesystem::path state, std::function<long long()> clock)
    : clock_(clock ? std::move(clock) : []() { return static_cast<long long>(std::time(nullptr)); }) {
#ifdef _WIN32
    (void)state;
    throw std::runtime_error(
        "Windows private state ACL implementation is pending; refusing insecure storage");
#else
    state = std::filesystem::absolute(state);
    if (!std::filesystem::exists(state)) {
        std::filesystem::create_directories(state);
        if (chmod(state.c_str(), 0700) != 0)
            throw std::runtime_error("Cannot secure state directory");
    }
    check_private(state, true);
    auto key_path = state / "server-verifier.key", db_path = state / "credentials.db";
    if (!std::filesystem::exists(key_path)) {
        if (std::filesystem::exists(db_path))
            throw std::runtime_error(
                "Server verifier key missing; refusing to invalidate existing credentials");
        std::array<unsigned char, 32> secret{};
        if (RAND_bytes(secret.data(), secret.size()) != 1)
            throw std::runtime_error("Secure random generator failed");
        write_private(key_path, std::string(reinterpret_cast<char *>(secret.data()), secret.size()));
        OPENSSL_cleanse(secret.data(), secret.size());
    }
    check_private(key_path, false);
    {
        std::ifstream file(key_path, std::ios::binary);
        server_key_ = std::string(std::istreambuf_iterator<char>(file), {});
    }
    if (server_key_.size() != 32)
        throw std::runtime_error("Invalid server verifier key");
    if (!std::filesystem::exists(db_path))
        write_private(db_path, "");
    check_private(db_path, false);
    if (sqlite3_open_v2(db_path.c_str(), &db_, SQLITE_OPEN_READWRITE | SQLITE_OPEN_FULLMUTEX, nullptr) !=
        SQLITE_OK) {
        if (db_)
            sqlite3_close(db_);
        db_ = nullptr;
        throw std::runtime_error("Cannot open credential database");
    }
    try {
        sqlite3_busy_timeout(db_, 3000);
        exec("PRAGMA journal_mode=DELETE; PRAGMA synchronous=FULL; PRAGMA secure_delete=ON; CREATE TABLE IF "
             "NOT EXISTS credentials(id TEXT PRIMARY KEY,name TEXT NOT NULL,project TEXT NOT "
             "NULL,environment TEXT NOT NULL,scopes TEXT NOT NULL,created_at INTEGER NOT NULL,expires_at "
             "INTEGER NOT NULL,revoked INTEGER NOT NULL DEFAULT 0,last_used INTEGER,verifier TEXT NOT "
             "NULL,admin INTEGER NOT NULL DEFAULT 0,usage_limit INTEGER NOT NULL DEFAULT 0,usage_count "
             "INTEGER NOT NULL DEFAULT 0);");
    } catch (...) {
        sqlite3_close(db_);
        db_ = nullptr;
        throw;
    }
#endif
}
KeyForge::~KeyForge() {
    if (db_)
        sqlite3_close(db_);
    if (!server_key_.empty())
        OPENSSL_cleanse(server_key_.data(), server_key_.size());
}
void KeyForge::exec(const char *sql) {
    if (sqlite3_exec(db_, sql, nullptr, nullptr, nullptr) != SQLITE_OK)
        throw std::runtime_error("Credential transaction failed");
}
std::string KeyForge::verifier(const std::string &token) const {
    unsigned char out[32];
    size_t length = 0;
    if (!EVP_Q_mac(nullptr, "HMAC", nullptr, "SHA256", nullptr, server_key_.data(), server_key_.size(),
                   reinterpret_cast<const unsigned char *>(token.data()), token.size(), out, sizeof out,
                   &length) ||
        length != 32)
        throw std::runtime_error("Credential verifier failed");
    return hex(out, length);
}
Json KeyForge::row(const std::string &id) {
    Statement s(db_, "SELECT "
                     "id,name,project,environment,scopes,created_at,expires_at,revoked,last_used,admin,usage_"
                     "limit,usage_count FROM credentials WHERE id=?");
    s.text(1, id);
    if (!s.step())
        throw ApiError(404, "RESOURCE_NOT_FOUND", "Credential not found.");
    Json result = {
        {"id", s.text(0)},
        {"name", s.text(1)},
        {"project", s.text(2)},
        {"environment", s.text(3)},
        {"scopes", Json::parse(s.text(4))},
        {"created_at", s.integer(5)},
        {"expires_at", s.integer(6)},
        {"revoked", s.integer(7) != 0},
        {"last_used_at", sqlite3_column_type(s.value, 8) == SQLITE_NULL ? Json(nullptr) : Json(s.integer(8))},
        {"administrator", s.integer(9) != 0},
        {"usage_limit", s.integer(10)},
        {"usage_count", s.integer(11)}};
    result["masked"] = std::string("ath_") + s.text(3) + "_" + id + "_...";
    result["status"] = s.integer(7) ? "revoked" : s.integer(6) <= clock_() ? "expired" : "active";
    return result;
}
void KeyForge::require_admin(const Identity &issuer) {
    if (!issuer.administrator || !issuer.scopes.contains("keys:manage"))
        throw ApiError(403, "ADMIN_REQUIRED", "Separate administrative identity required.");
    auto current = row(issuer.id);
    if (!current["administrator"].get<bool>() || current["revoked"].get<bool>() ||
        current["expires_at"].get<long long>() <= clock_())
        throw ApiError(401, "INVALID_CREDENTIAL", "Administrative credential is no longer valid.");
    if (current["project"] != issuer.project || current["environment"] != issuer.environment)
        throw ApiError(403, "CONTEXT_MISMATCH", "Administrative context mismatch.");
}
Json KeyForge::insert(const Json &request, bool admin) {
    auto id = random_hex(12);
    auto token = "ath_" + request["environment"].get<std::string>() + "_" + id + "_" + random_hex(32);
    Statement s(db_, "INSERT INTO "
                     "credentials(id,name,project,environment,scopes,created_at,expires_at,verifier,admin,"
                     "usage_limit) VALUES(?,?,?,?,?,?,?,?,?,?)");
    s.text(1, id);
    s.text(2, request["name"]);
    s.text(3, request["project"]);
    s.text(4, request["environment"]);
    s.text(5, request["scopes"].dump());
    s.integer(6, clock_());
    s.integer(7, request["expires_at"].get<long long>());
    s.text(8, verifier(token));
    s.integer(9, admin);
    s.integer(10, request.value("usage_limit", 0LL));
    s.step();
    auto result = row(id);
    result["secret"] = token;
    return result;
}
Json KeyForge::bootstrap(const std::string &project, const std::string &environment) {
    if (!std::regex_match(project, std::regex("[A-Za-z0-9_-]{1,64}")) ||
        (environment != "test" && environment != "live"))
        throw ApiError(400, "INVALID_REQUEST", "Invalid bootstrap context.");
    std::lock_guard lock(mutex_);
    exec("BEGIN IMMEDIATE");
    try {
        Statement count(db_, "SELECT COUNT(*) FROM credentials");
        count.step();
        if (count.integer(0) != 0)
            throw ApiError(409, "ALREADY_INITIALIZED",
                           "Bootstrap is only available for an empty credential store.");
        auto value = insert({{"name", "Local administrator"},
                             {"project", project},
                             {"environment", environment},
                             {"scopes", all_scopes()},
                             {"expires_at", clock_() + 365 * 86400LL}},
                            true);
        exec("COMMIT");
        return value;
    } catch (...) {
        exec("ROLLBACK");
        throw;
    }
}
Identity KeyForge::authenticate(const std::string &token, const std::string &project,
                                const std::string &environment) {
    std::smatch match;
    if (!std::regex_match(token, match, std::regex("ath_(test|live)_([0-9a-f]{24})_([0-9a-f]{64})")))
        throw ApiError(401, "INVALID_CREDENTIAL", "Missing, invalid, expired or revoked credential.");
    std::lock_guard lock(mutex_);
    auto id = match[2].str();
    Statement s(db_, "SELECT verifier FROM credentials WHERE id=?");
    s.text(1, id);
    if (!s.step())
        throw ApiError(401, "INVALID_CREDENTIAL", "Missing, invalid, expired or revoked credential.");
    auto expected = s.text(0), actual = verifier(token);
    if (expected.size() != actual.size() || CRYPTO_memcmp(expected.data(), actual.data(), actual.size()) != 0)
        throw ApiError(401, "INVALID_CREDENTIAL", "Missing, invalid, expired or revoked credential.");
    auto record = row(id);
    auto now = clock_();
    if (record["revoked"].get<bool>() || record["expires_at"].get<long long>() <= now)
        throw ApiError(401, "INVALID_CREDENTIAL", "Missing, invalid, expired or revoked credential.");
    if (record["project"] != project || record["environment"] != environment || match[1].str() != environment)
        throw ApiError(403, "CONTEXT_MISMATCH", "Credential project or environment mismatch.");
    if (record["usage_limit"].get<long long>() > 0 &&
        record["usage_count"].get<long long>() >= record["usage_limit"].get<long long>())
        throw ApiError(429, "USAGE_LIMIT_EXCEEDED", "Credential usage limit exceeded.");
    if (!windows_.contains(id) && windows_.size() >= 4096) {
        for (auto it = windows_.begin(); it != windows_.end();)
            if (it->second.minute != now / 60)
                it = windows_.erase(it);
            else
                ++it;
        if (windows_.size() >= 4096)
            throw ApiError(503, "SERVICE_BUSY", "Credential rate limiter is at capacity.");
    }
    auto &window = windows_[id];
    if (window.minute != now / 60)
        window = {now / 60, 0};
    if (window.count >= 60)
        throw ApiError(429, "RATE_LIMIT_EXCEEDED", "Credential minute limit exceeded.");
    window.count++;
    Statement used(db_, "UPDATE credentials SET last_used=?,usage_count=usage_count+1 WHERE id=?");
    used.integer(1, now);
    used.text(2, id);
    used.step();
    Identity result{id,
                    project,
                    environment,
                    {},
                    record["administrator"].get<bool>(),
                    record["expires_at"].get<long long>()};
    for (auto &scope : record["scopes"])
        result.scopes.insert(scope.get<std::string>());
    // Bootstrap administrators remain able to provision newly introduced lab
    // scopes after an upgrade. Regular credential grants remain unchanged.
    if (result.administrator && result.scopes.contains("keys:manage"))
        for (const auto &scope : {"lab:read", "lab:operate", "lab:approve", "lab:promote"})
            result.scopes.insert(scope);
    return result;
}
Json KeyForge::create(const Identity &issuer, const Json &request) {
    std::lock_guard lock(mutex_);
    require_admin(issuer);
    const std::set<std::string> allowed = {"name",   "project",    "environment",
                                           "scopes", "expires_at", "usage_limit"};
    if (!request.is_object())
        throw ApiError(400, "INVALID_REQUEST", "Expected credential object.");
    for (auto it = request.begin(); it != request.end(); ++it)
        if (!allowed.contains(it.key()))
            throw ApiError(400, "INVALID_REQUEST", "Unknown credential field.");
    for (auto key : {"name", "project", "environment"})
        if (!request.contains(key) || !request[key].is_string() ||
            request[key].get_ref<const std::string &>().empty() ||
            request[key].get_ref<const std::string &>().size() > 128)
            throw ApiError(400, "INVALID_REQUEST", "Credential name and context must be nonempty text.");
    if (request["project"] != issuer.project || request["environment"] != issuer.environment)
        throw ApiError(403, "CONTEXT_MISMATCH",
                       "Cannot issue a credential outside the administrative context.");
    if (!request.contains("expires_at") || !request["expires_at"].is_number_integer())
        throw ApiError(400, "INVALID_REQUEST", "An expiration timestamp is required.");
    auto expiry = request["expires_at"].get<long long>();
    if (expiry <= clock_() || expiry > clock_() + 365 * 86400LL || expiry > issuer.expires_at)
        throw ApiError(400, "INVALID_REQUEST",
                       "Expiration must be in the future, within one year and within issuer lifetime.");
    if (!request.contains("scopes") || !request["scopes"].is_array() || request["scopes"].empty() ||
        request["scopes"].size() > 16)
        throw ApiError(400, "INVALID_REQUEST", "Select one or more nonadministrative scopes.");
    std::set<std::string> unique;
    for (const auto &scope : request["scopes"]) {
        if (!scope.is_string())
            throw ApiError(400, "INVALID_REQUEST", "Scope must be text.");
        auto value = scope.get<std::string>();
        if (value == "keys:manage" || !issuer.scopes.contains(value))
            throw ApiError(403, "INSUFFICIENT_PERMISSION",
                           "Cannot issue administrative or unowned permissions.");
        if (!unique.insert(value).second)
            throw ApiError(400, "INVALID_REQUEST", "Duplicate scopes are not allowed.");
    }
    if (request.contains("usage_limit") &&
        (!request["usage_limit"].is_number_integer() || request["usage_limit"].get<long long>() < 0 ||
         request["usage_limit"].get<long long>() > 1000000000))
        throw ApiError(400, "INVALID_REQUEST", "Usage limit must be an integer in [0, 1000000000].");
    return insert(request, false);
}
Json KeyForge::list(const Identity &issuer) {
    std::lock_guard lock(mutex_);
    require_admin(issuer);
    Statement s(db_,
                "SELECT id FROM credentials WHERE project=? AND environment=? ORDER BY created_at DESC,id");
    s.text(1, issuer.project);
    s.text(2, issuer.environment);
    Json result = Json::array();
    while (s.step())
        result.push_back(row(s.text(0)));
    return result;
}
Json KeyForge::inspect(const Identity &issuer, const std::string &id) {
    std::lock_guard lock(mutex_);
    require_admin(issuer);
    auto result = row(id);
    if (result["project"] != issuer.project || result["environment"] != issuer.environment)
        throw ApiError(404, "RESOURCE_NOT_FOUND", "Credential not found.");
    return result;
}
void KeyForge::revoke(const Identity &issuer, const std::string &id) {
    std::lock_guard lock(mutex_);
    require_admin(issuer);
    auto record = row(id);
    if (record["project"] != issuer.project || record["environment"] != issuer.environment)
        throw ApiError(404, "RESOURCE_NOT_FOUND", "Credential not found.");
    if (id == issuer.id)
        throw ApiError(409, "ADMIN_RECOVERY_REQUIRED",
                       "Rotate the active administrator instead of revoking it.");
    Statement s(db_, "UPDATE credentials SET revoked=1 WHERE id=?");
    s.text(1, id);
    s.step();
    windows_.erase(id);
}
Json KeyForge::rotate(const Identity &issuer, const std::string &id, long long transition) {
    std::lock_guard lock(mutex_);
    require_admin(issuer);
    if (transition < 0 || transition > 3600)
        throw ApiError(400, "INVALID_REQUEST", "Transition must be 0–3600 seconds.");
    auto old = row(id);
    if (old["project"] != issuer.project || old["environment"] != issuer.environment)
        throw ApiError(404, "RESOURCE_NOT_FOUND", "Credential not found.");
    if (old["status"] != "active")
        throw ApiError(409, "CREDENTIAL_INACTIVE", "Only active credentials can be rotated.");
    exec("BEGIN IMMEDIATE");
    try {
        auto replacement = insert(old, old["administrator"].get<bool>());
        Statement s(db_, "UPDATE credentials SET revoked=?,expires_at=? WHERE id=?");
        s.integer(1, transition == 0);
        s.integer(2, transition == 0 ? old["expires_at"].get<long long>()
                                     : std::min(old["expires_at"].get<long long>(), clock_() + transition));
        s.text(3, id);
        s.step();
        exec("COMMIT");
        replacement["previous_id"] = id;
        replacement["transition_seconds"] = transition;
        windows_.erase(id);
        return replacement;
    } catch (...) {
        exec("ROLLBACK");
        throw;
    }
}
} // namespace athena
