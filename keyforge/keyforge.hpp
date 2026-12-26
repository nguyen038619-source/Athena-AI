#pragma once
#include "communication/contracts/contracts.hpp"
#include <filesystem>
#include <functional>
#include <map>
#include <mutex>
#include <set>
#include <sqlite3.h>
namespace athena {
std::string random_hex(size_t bytes);
struct Identity {
    std::string id, project, environment;
    std::set<std::string> scopes;
    bool administrator = false;
    long long expires_at = 0;
};
class KeyForge {
  public:
    explicit KeyForge(std::filesystem::path state, std::function<long long()> clock = {});
    ~KeyForge();
    KeyForge(const KeyForge &) = delete;
    KeyForge &operator=(const KeyForge &) = delete;
    Json bootstrap(const std::string &project, const std::string &environment);
    Identity authenticate(const std::string &token, const std::string &project,
                          const std::string &environment);
    Json create(const Identity &issuer, const Json &request);
    Json list(const Identity &issuer);
    Json inspect(const Identity &issuer, const std::string &id);
    void revoke(const Identity &issuer, const std::string &id);
    Json rotate(const Identity &issuer, const std::string &id, long long transition);

  private:
    sqlite3 *db_{};
    std::string server_key_;
    std::mutex mutex_;
    std::function<long long()> clock_;
    struct Window {
        long long minute = 0, count = 0;
    };
    std::map<std::string, Window> windows_;
    void exec(const char *sql);
    std::string verifier(const std::string &token) const;
    void require_admin(const Identity &);
    Json insert(const Json &request, bool admin);
    Json row(const std::string &id);
};
} // namespace athena
