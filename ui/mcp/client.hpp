#pragma once
#include <atomic>
#include <deque>
#include <mutex>
#include <nlohmann/json.hpp>
#include <optional>
#include <string>
#include <thread>
#include <utility>
#include <vector>
namespace athena {
struct McpReply {
    int id;
    std::string tool;
    bool ok;
    nlohmann::json data;
    std::string error;
};
// Talks to the local MCP bridge over stdin/stdout. One worker thread owns the child process.
class McpClient {
  public:
    McpClient(std::vector<std::string> command, std::string directory);
    ~McpClient();
    McpClient(const McpClient &) = delete;
    McpClient &operator=(const McpClient &) = delete;
    int request(std::string tool, nlohmann::json arguments = nlohmann::json::object());
    std::vector<McpReply> poll();
    bool failed() const;

  private:
    struct Call {
        int id;
        std::string tool;
        nlohmann::json arguments;
    };
    void run();
    bool serve();
    bool pump(int timeout_ms);
    bool send(const nlohmann::json &message);
    std::optional<nlohmann::json> exchange(int id, const nlohmann::json &message, int timeout_ms);
    void finish(McpReply reply);
    void end_child();
    void wake();

    std::vector<std::string> command_;
    std::string directory_;
    std::mutex mutex_;
    std::deque<Call> queue_;       // guarded by mutex_
    std::vector<McpReply> done_;   // guarded by mutex_
    std::string stopped_;          // guarded by mutex_; why the bridge is gone
    int next_id_ = 1;              // guarded by mutex_; 0 is the handshake
    std::atomic<bool> failed_{false}, stop_{false};
    int wake_[2]{-1, -1};
    int pid_ = -1, in_ = -1, out_ = -1; // worker thread only
    std::string outgoing_, incoming_;   // worker thread only
    size_t scanned_ = 0;                // worker thread only
    std::thread worker_;
};
// Call find_project first: find_python then also looks in that project's .venv.
std::string find_project(const char *executable);
std::string find_python();
std::vector<std::string> bridge_command(const std::string &python, const std::string &teacher,
                                        const std::string &student);
std::string choose_file(const std::string &prompt);
} // namespace athena
