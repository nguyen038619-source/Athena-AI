#include "ui/mcp/client.hpp"
#include <algorithm>
#include <chrono>
#include <cstdlib>
#include <filesystem>
#ifndef _WIN32
#include <cerrno>
#include <csignal>
#include <fcntl.h>
#include <poll.h>
#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>
extern char **environ;
#endif
namespace athena {
using nlohmann::json;
namespace fs = std::filesystem;
namespace {
std::string environment(const char *name) {
    auto value = std::getenv(name);
    return value ? value : "";
}
std::mutex project_mutex;
std::string project_folder;
#ifndef _WIN32
using Clock = std::chrono::steady_clock;
constexpr size_t max_request = 1048576; // The bridge closes on anything longer.
constexpr size_t max_reply = 16 * 1048576;
constexpr int handshake_ms = 30000, grace_ms = 3000;

std::mutex spawn_mutex; // Keeps a new pipe from leaking into a child started by another thread.

void close_fd(int &fd) {
    if (fd >= 0)
        ::close(fd);
    fd = -1;
}
// Both ends are close-on-exec and stay clear of the standard descriptors.
bool make_pipe(int (&ends)[2]) {
    int raw[2];
    if (::pipe(raw))
        return false;
    ends[0] = ::fcntl(raw[0], F_DUPFD_CLOEXEC, 3);
    ends[1] = ::fcntl(raw[1], F_DUPFD_CLOEXEC, 3);
    ::close(raw[0]);
    ::close(raw[1]);
    if (ends[0] >= 0 && ends[1] >= 0)
        return true;
    close_fd(ends[0]);
    close_fd(ends[1]);
    return false;
}
void nonblocking(int fd) { ::fcntl(fd, F_SETFL, ::fcntl(fd, F_GETFL) | O_NONBLOCK); }

struct Child {
    int pid = -1, in = -1, out = -1;
};
// The child leads its own process group, so anything it started can be ended with it.
Child spawn(const std::vector<std::string> &command, const std::string &directory) {
    Child child;
    if (command.empty() || command[0].empty())
        return child;
    std::vector<char *> arguments;
    for (auto &part : command)
        arguments.push_back(const_cast<char *>(part.c_str()));
    arguments.push_back(nullptr);
    std::lock_guard lock(spawn_mutex);
    int input[2]{-1, -1}, output[2]{-1, -1};
    if (!make_pipe(input))
        return child;
    if (!make_pipe(output)) {
        close_fd(input[0]);
        close_fd(input[1]);
        return child;
    }
    posix_spawn_file_actions_t actions;
    posix_spawnattr_t attributes;
    posix_spawn_file_actions_init(&actions);
    posix_spawnattr_init(&attributes);
    posix_spawn_file_actions_adddup2(&actions, input[0], 0);
    posix_spawn_file_actions_adddup2(&actions, output[1], 1);
    posix_spawn_file_actions_addopen(&actions, 2, "/dev/null", O_WRONLY, 0);
    int error = 0;
    if (!directory.empty()) {
#ifdef __clang__
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
#endif
        error = posix_spawn_file_actions_addchdir_np(&actions, directory.c_str());
#ifdef __clang__
#pragma clang diagnostic pop
#endif
    }
    sigset_t none, defaults;
    sigemptyset(&none);
    sigemptyset(&defaults);
    for (int number : {SIGPIPE, SIGTERM, SIGINT})
        sigaddset(&defaults, number);
    posix_spawnattr_setsigmask(&attributes, &none);
    posix_spawnattr_setsigdefault(&attributes, &defaults);
    posix_spawnattr_setpgroup(&attributes, 0);
    short flags = POSIX_SPAWN_SETSIGMASK | POSIX_SPAWN_SETSIGDEF | POSIX_SPAWN_SETPGROUP;
#ifdef POSIX_SPAWN_CLOEXEC_DEFAULT
    flags |= POSIX_SPAWN_CLOEXEC_DEFAULT;
#endif
    posix_spawnattr_setflags(&attributes, flags);
    pid_t pid = -1;
    if (!error)
        error = posix_spawnp(&pid, arguments[0], &actions, &attributes, arguments.data(), environ);
    posix_spawn_file_actions_destroy(&actions);
    posix_spawnattr_destroy(&attributes);
    close_fd(input[0]);
    close_fd(output[1]);
    if (error) {
        close_fd(input[1]);
        close_fd(output[0]);
        return child;
    }
    nonblocking(input[1]);
    nonblocking(output[0]);
    child.pid = pid;
    child.in = input[1];
    child.out = output[0];
    return child;
}
// Wait without reaping, so the process group id cannot be reused before the group is ended.
bool exited(int pid, int timeout_ms) {
    auto deadline = Clock::now() + std::chrono::milliseconds(timeout_ms);
    while (true) {
        siginfo_t info{};
        int result = ::waitid(P_PID, static_cast<id_t>(pid), &info, WEXITED | WNOHANG | WNOWAIT);
        if ((result == 0 && info.si_pid == pid) || (result < 0 && errno != EINTR))
            return true;
        if (Clock::now() >= deadline)
            return false;
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
    }
}
int reap(int pid) {
    ::kill(-pid, SIGKILL);
    int status = 0;
    while (::waitpid(pid, &status, 0) < 0)
        if (errno != EINTR)
            return -1;
    return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
}
// Run a short helper. A negative timeout waits for as long as the helper stays open.
std::optional<std::string> output_of(const std::vector<std::string> &command, int timeout_ms) {
    auto child = spawn(command, "");
    if (child.pid < 0)
        return {};
    close_fd(child.in);
    std::string text;
    auto deadline = Clock::now() + std::chrono::milliseconds(std::max(timeout_ms, 0));
    bool ended = false;
    while (!ended) {
        int left = -1;
        if (timeout_ms >= 0) {
            left = static_cast<int>(
                std::chrono::duration_cast<std::chrono::milliseconds>(deadline - Clock::now()).count());
            if (left <= 0)
                break;
        }
        pollfd item{child.out, POLLIN, 0};
        if (::poll(&item, 1, left) <= 0)
            continue;
        char buffer[4096];
        auto count = ::read(child.out, buffer, sizeof buffer);
        if (count > 0 && text.size() < 65536)
            text.append(buffer, static_cast<size_t>(count));
        else if (count == 0 || (count < 0 && errno != EINTR && errno != EAGAIN))
            ended = true;
    }
    close_fd(child.out);
    if (ended)
        exited(child.pid, 2000);
    if (reap(child.pid) != 0 || !ended)
        return {};
    return text;
}
bool good_python(const std::string &path) {
    return output_of({path, "-I", "-c", "import sys; raise SystemExit(sys.version_info < (3, 11))"}, 5000)
        .has_value();
}
#endif
} // namespace

#ifdef _WIN32
McpClient::McpClient(std::vector<std::string> command, std::string directory)
    : command_(std::move(command)), directory_(std::move(directory)), stopped_("BRIDGE_NOT_SUPPORTED") {
    failed_ = true;
}
McpClient::~McpClient() = default;
void McpClient::wake() {}
#else
McpClient::McpClient(std::vector<std::string> command, std::string directory)
    : command_(std::move(command)), directory_(std::move(directory)) {
    {
        std::lock_guard lock(spawn_mutex);
        if (!make_pipe(wake_)) {
            stopped_ = "BRIDGE_COULD_NOT_START";
            failed_ = true;
            return;
        }
    }
    nonblocking(wake_[0]);
    nonblocking(wake_[1]);
    worker_ = std::thread([this] { run(); });
}
McpClient::~McpClient() {
    stop_ = true;
    wake();
    if (worker_.joinable())
        worker_.join();
    close_fd(wake_[0]);
    close_fd(wake_[1]);
}
void McpClient::wake() {
    char byte = 0;
    if (wake_[1] >= 0)
        while (::write(wake_[1], &byte, 1) < 0 && errno == EINTR) {
        } // A full pipe already means the worker will wake.
}
void McpClient::run() {
    sigset_t pipe_signal;
    sigemptyset(&pipe_signal);
    sigaddset(&pipe_signal, SIGPIPE);
    pthread_sigmask(SIG_BLOCK, &pipe_signal, nullptr); // A dead bridge must not end the app.
    std::string reason = "BRIDGE_COULD_NOT_START";
    try {
        auto child = spawn(command_, directory_);
        pid_ = child.pid;
        in_ = child.in;
        out_ = child.out;
        if (pid_ >= 0 && serve())
            reason = "BRIDGE_STOPPED";
    } catch (const std::exception &) {
        reason = "BRIDGE_STOPPED";
    }
    {
        std::lock_guard lock(mutex_);
        stopped_ = reason;
        failed_ = true;
        for (auto &call : queue_)
            done_.push_back({call.id, call.tool, false, nullptr, reason});
        queue_.clear();
    }
    end_child();
}
// Returns true if the handshake worked, once the bridge has ended or the app is closing.
bool McpClient::serve() {
    auto hello = exchange(0,
                          {{"jsonrpc", "2.0"},
                           {"id", 0},
                           {"method", "initialize"},
                           {"params",
                            {{"protocolVersion", "2025-06-18"},
                             {"capabilities", json::object()},
                             {"clientInfo", {{"name", "athena-desktop"}, {"version", "0.1.0"}}}}}},
                          handshake_ms);
    if (!hello || !hello->contains("result"))
        return false;
    if (!send({{"jsonrpc", "2.0"}, {"method", "notifications/initialized"}}))
        return true;
    while (!stop_) {
        std::optional<Call> call;
        {
            std::lock_guard lock(mutex_);
            if (!queue_.empty())
                call = queue_.front(); // Stays queued until answered, so a dead bridge fails it too.
        }
        if (!call) {
            if (!pump(-1))
                return true;
            incoming_.clear(); // Nothing was asked, so nothing here is an answer.
            scanned_ = 0;
            continue;
        }
        McpReply reply{call->id, call->tool, false, nullptr, "TOOL_FAILED"};
        json message{{"jsonrpc", "2.0"},
                     {"id", call->id},
                     {"method", "tools/call"},
                     {"params", {{"name", call->tool}, {"arguments", call->arguments}}}};
        if (message.dump(-1, ' ', false, json::error_handler_t::replace).size() >= max_request) {
            reply.error = "MESSAGE_TOO_LONG";
            finish(std::move(reply));
            continue;
        }
        auto answer = exchange(call->id, message, -1);
        if (!answer)
            return true;
        if (auto result = answer->find("result"); result != answer->end() && result->is_object()) {
            if (auto data = result->find("structuredContent"); data != result->end())
                reply.data = *data;
            else if (auto content = result->find("content"); content != result->end() && content->is_array()) {
                std::string text;
                for (auto &part : *content)
                    if (part.is_object() && part.contains("text") && part["text"].is_string())
                        text += part["text"].get<std::string>();
                reply.data = json::parse(text, nullptr, false);
                if (reply.data.is_discarded())
                    reply.data = text;
            }
            auto bad = result->find("isError");
            reply.ok = bad == result->end() || !bad->is_boolean() || !bad->get<bool>();
        }
        if (reply.ok)
            reply.error.clear();
        else if (reply.data.is_object() && reply.data.contains("error") && reply.data["error"].is_string())
            reply.error = reply.data["error"].get<std::string>();
        finish(std::move(reply));
    }
    return true;
}
void McpClient::finish(McpReply reply) {
    std::lock_guard lock(mutex_);
    queue_.pop_front();
    done_.push_back(std::move(reply));
}
// Move bytes both ways once. False means the bridge has gone or the app is closing.
bool McpClient::pump(int timeout_ms) {
    if (stop_)
        return false;
    pollfd items[3]{{wake_[0], POLLIN, 0}, {out_, POLLIN, 0}, {outgoing_.empty() ? -1 : in_, POLLOUT, 0}};
    if (::poll(items, 3, timeout_ms) < 0)
        return errno == EINTR;
    if (items[0].revents) {
        char drain[64];
        while (::read(wake_[0], drain, sizeof drain) > 0) {
        }
    }
    if (stop_)
        return false;
    if (items[2].revents) {
        auto count = ::write(in_, outgoing_.data(), outgoing_.size());
        if (count > 0)
            outgoing_.erase(0, static_cast<size_t>(count));
        else if (count < 0 && errno != EAGAIN && errno != EINTR)
            return false;
    }
    if (items[1].revents) {
        char buffer[65536];
        auto count = ::read(out_, buffer, sizeof buffer);
        if (count == 0 || (count < 0 && errno != EAGAIN && errno != EINTR))
            return false;
        if (count > 0)
            incoming_.append(buffer, static_cast<size_t>(count));
    }
    return true;
}
bool McpClient::send(const json &message) {
    outgoing_ += message.dump(-1, ' ', false, json::error_handler_t::replace) + "\n";
    while (!outgoing_.empty())
        if (!pump(-1))
            return false;
    return true;
}
std::optional<json> McpClient::exchange(int id, const json &message, int timeout_ms) {
    auto deadline = Clock::now() + std::chrono::milliseconds(std::max(timeout_ms, 0));
    outgoing_ += message.dump(-1, ' ', false, json::error_handler_t::replace) + "\n";
    while (true) {
        for (size_t end; (end = incoming_.find('\n', scanned_)) != std::string::npos;) {
            auto line = json::parse(incoming_.begin(), incoming_.begin() + static_cast<std::ptrdiff_t>(end),
                                    nullptr, false);
            incoming_.erase(0, end + 1);
            scanned_ = 0;
            if (line.is_object() && !line.contains("method") && line.contains("id") &&
                line["id"].is_number_integer() && line["id"] == id)
                return line;
        }
        scanned_ = incoming_.size();
        if (incoming_.size() > max_reply)
            return {};
        int left = -1;
        if (timeout_ms >= 0) {
            left = static_cast<int>(
                std::chrono::duration_cast<std::chrono::milliseconds>(deadline - Clock::now()).count());
            if (left <= 0)
                return {};
        }
        if (!pump(left))
            return {};
    }
}
void McpClient::end_child() {
    if (pid_ >= 0) {
        // Ask first: on SIGTERM the bridge stops the training run it started.
        ::kill(pid_, SIGTERM);
        exited(pid_, grace_ms);
        reap(pid_);
        pid_ = -1;
    }
    close_fd(in_);
    close_fd(out_);
}
#endif

int McpClient::request(std::string tool, json arguments) {
    int id;
    {
        std::lock_guard lock(mutex_);
        id = next_id_++;
        if (failed_)
            done_.push_back({id, std::move(tool), false, nullptr, stopped_});
        else
            queue_.push_back({id, std::move(tool), std::move(arguments)});
    }
    wake();
    return id;
}
std::vector<McpReply> McpClient::poll() {
    std::lock_guard lock(mutex_);
    return std::exchange(done_, {});
}
bool McpClient::failed() const { return failed_; }

std::string find_project(const char *executable) {
    auto holds = [](const fs::path &folder) {
        std::error_code error;
        return !folder.empty() && fs::is_regular_file(folder / "training_lab/mcp_bridge.py", error);
    };
    std::error_code error;
    fs::path found;
    if (auto root = environment("ATHENA_ROOT"); holds(root))
        found = fs::absolute(root, error);
    if (found.empty() && executable && *executable) {
        auto folder = fs::weakly_canonical(fs::absolute(executable, error), error).parent_path();
        while (!folder.empty() && !holds(folder) && folder != folder.parent_path())
            folder = folder.parent_path();
        if (holds(folder))
            found = folder;
    }
#ifdef ATHENA_ROOT_DIR
    if (found.empty() && holds(ATHENA_ROOT_DIR))
        found = ATHENA_ROOT_DIR;
#endif
    std::lock_guard lock(project_mutex);
    return project_folder = found.string();
}
std::string find_python() {
#ifdef _WIN32
    return {};
#else
    if (auto chosen = environment("ATHENA_PYTHON"); !chosen.empty() && good_python(chosen))
        return chosen;
    std::string project;
    {
        std::lock_guard lock(project_mutex);
        project = project_folder;
    }
    if (project.empty())
        project = find_project(nullptr);
    std::vector<fs::path> folders;
    if (!project.empty())
        folders.push_back(fs::path(project) / ".venv/bin");
    folders.insert(folders.end(), {"/opt/homebrew/bin", "/usr/local/bin"});
    auto path = environment("PATH");
    for (size_t start = 0; start < path.size();) {
        auto end = std::min(path.find(':', start), path.size());
        if (end > start)
            folders.emplace_back(path.substr(start, end - start));
        start = end + 1;
    }
    for (size_t i = 0; i < folders.size(); ++i) {
        if (std::find(folders.begin(), folders.begin() + static_cast<std::ptrdiff_t>(i), folders[i]) !=
            folders.begin() + static_cast<std::ptrdiff_t>(i))
            continue;
#ifdef __APPLE__
        if (folders[i] == "/usr/bin")
            continue; // Apple's copy is too old, and opens an installer on a Mac without developer tools.
#endif
        for (auto name : {"python3", "python3.14", "python3.13", "python3.12", "python3.11"}) {
            auto candidate = (folders[i] / name).string();
            if (::access(candidate.c_str(), X_OK) == 0 && good_python(candidate))
                return candidate;
        }
    }
    return {};
#endif
}
std::vector<std::string> bridge_command(const std::string &python, const std::string &teacher,
                                        const std::string &student) {
    std::vector<std::string> command{python, "-m", "training_lab", "mcp"};
    if (!teacher.empty())
        command.push_back("--teacher=" + teacher);
    if (!student.empty())
        command.push_back("--student=" + student);
    if (!teacher.empty() && !student.empty())
        command.push_back("--allow-training");
    return command;
}
std::string choose_file([[maybe_unused]] const std::string &prompt) {
#ifdef __APPLE__
    auto text = output_of({"/usr/bin/osascript", "-e", "on run argv", "-e", "tell me to activate", "-e",
                           "return POSIX path of (choose file with prompt (item 1 of argv))", "-e", "end run",
                           "--", prompt},
                          -1);
    if (!text)
        return {};
    if (!text->empty() && text->back() == '\n')
        text->pop_back();
    return *text;
#else
    return {};
#endif
}
} // namespace athena
