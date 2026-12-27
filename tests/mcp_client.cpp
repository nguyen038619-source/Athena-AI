// Exercises the native MCP client against the real bridge. Loads no model.
#include "ui/mcp/client.hpp"
#include <cerrno>
#include <chrono>
#include <csignal>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <unistd.h>
using namespace athena;
using Clock = std::chrono::steady_clock;
static void check(bool good, const std::string &what) {
    if (!good) {
        std::cerr << "FAILED: " << what << '\n';
        std::exit(1);
    }
}
static std::vector<McpReply> wait_for(McpClient &client, size_t count) {
    std::vector<McpReply> all;
    auto deadline = Clock::now() + std::chrono::seconds(30);
    while (all.size() < count && Clock::now() < deadline) {
        for (auto &reply : client.poll())
            all.push_back(reply);
        std::this_thread::sleep_for(std::chrono::milliseconds(2));
    }
    check(all.size() == count, "expected " + std::to_string(count) + " replies");
    return all;
}
static double seconds(Clock::time_point start) { return std::chrono::duration<double>(Clock::now() - start).count(); }
int main(int, char **argv) {
    auto root = find_project(argv[0]);
    if (root.empty()) {
        ::setenv("ATHENA_ROOT", std::filesystem::current_path().c_str(), 1);
        root = find_project(argv[0]);
    }
    check(!root.empty(), "project found");
    ::setenv("PATH", "/usr/bin:/bin", 1); // What an app opened from Finder gets.
    auto python = find_python();
    if (python.empty()) {
        std::cout << "Skipped: no Python 3.11 or newer.\n";
        return 0;
    }
    check(bridge_command(python, "/t", "").back() == "--teacher=/t", "one model never allows training");
    check(bridge_command(python, "/t", "/s").back() == "--allow-training", "both models allow training");
    {
        auto start = Clock::now();
        McpClient client(bridge_command(python, "", ""), root);
        check(seconds(start) < .5, "starting does not block");
        int first = client.request("recorded_results");
        int second = client.request("check_code", {{"code", "def f(x):\n    return x\n# \xc3\xa9"}, {"language", "python"}});
        int third = client.request("no_such_tool");
        client.request("check_code", {{"code", std::string(2000000, 'x')}, {"language", "python"}});
        client.request("check_code", {{"code", std::string("x = 1 # \xff")}, {"language", "python"}});
        client.request("bridge_status");
        auto replies = wait_for(client, 6);
        check(replies[0].id == first && replies[0].ok && replies[0].tool == "recorded_results", "first reply");
        check(replies[0].data["scores"]["athena_round_two"]["tasks_solved"] == 4, "recorded score");
        check(replies[1].id == second && replies[1].ok && replies[1].data["code_was_run"] == false, "code check");
        check(replies[2].id == third && !replies[2].ok && replies[2].error == "UNKNOWN_TOOL", "unknown tool");
        check(!replies[3].ok && replies[3].error == "MESSAGE_TOO_LONG", "oversized request");
        check(replies[4].ok, "invalid UTF-8 is replaced");
        check(replies[5].ok && replies[5].data["training_allowed_by_owner"] == false, "bridge survived");
        check(!client.failed(), "still running");
    }
    auto patched = [&](const std::string &body) {
        return std::vector<std::string>{python, "-c",
                                        "import os,signal,sys,time\nfrom training_lab import mcp_bridge as m\n"
                                        "signal.signal(signal.SIGTERM, m.interrupted)\n" +
                                            body};
    };
    {
        McpClient client(patched("m.Bridge.recorded_results=lambda s: os._exit(3)\nm.serve(m.Bridge())"), root);
        client.request("recorded_results");
        client.request("bridge_status");
        for (auto &reply : wait_for(client, 2))
            check(!reply.ok && reply.error == "BRIDGE_STOPPED", "a dead bridge fails every request");
        check(client.failed(), "failure is visible");
        client.request("bridge_status");
        check(wait_for(client, 1)[0].error == "BRIDGE_STOPPED", "late requests fail at once");
    }
    for (int delay : {0, 1, 20, 60, 150}) {
        auto start = Clock::now();
        {
            McpClient client(bridge_command(python, "", ""), root);
            client.request("recorded_results");
            std::this_thread::sleep_for(std::chrono::milliseconds(delay));
        }
        check(seconds(start) < 3, "quick destruction");
    }
    // A stand-in run (only sleeps) must end with the app, also while a request is waiting.
    auto folder = std::filesystem::temp_directory_path() / ("athena-mcp-" + std::to_string(::getpid()));
    std::filesystem::create_directories(folder);
    std::ofstream(folder / "model.gguf") << "x";
    auto quote = [](const std::filesystem::path &path) { return nlohmann::json(path.string()).dump(); };
    {
        McpClient client(patched("b=m.Bridge(" + quote(folder / "model.gguf") + "," + quote(folder / "model.gguf") +
                                 ",runs=" + quote(folder / "runs") +
                                 ")\n"
                                 "b.command=lambda *a:[sys.executable,'-c','import time;time.sleep(60)']\n"
                                 "m.Bridge.recorded_results=lambda s: (open(" +
                                 quote(folder / "pid") +
                                 ",'w').write(str(s.process.pid)+' '), time.sleep(60))\nm.serve(b)"),
                         root);
        client.request("plan_training", {{"goal", "Learn errors"}});
        check(wait_for(client, 1)[0].ok, "stand-in run started");
        client.request("recorded_results");
        for (int i = 0; i < 1000 && !(std::filesystem::exists(folder / "pid") && std::filesystem::file_size(folder / "pid")); ++i)
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
    }
    int run = 0;
    std::ifstream(folder / "pid") >> run;
    check(run > 0 && ::kill(run, 0) < 0 && errno == ESRCH, "closing the app ends its run");
    std::filesystem::remove_all(folder);
    {
        auto start = Clock::now();
        {
            McpClient client({python, "-c", "import signal,time;signal.signal(15,signal.SIG_IGN);time.sleep(60)"}, root);
            std::this_thread::sleep_for(std::chrono::milliseconds(300));
        }
        check(seconds(start) < 6, "a stuck bridge is ended");
    }
    for (auto &command : {std::vector<std::string>{"/no/such/python"}, std::vector<std::string>{}}) {
        McpClient client(command, root);
        client.request("recorded_results");
        check(wait_for(client, 1)[0].error == "BRIDGE_COULD_NOT_START", "missing command");
        check(client.failed(), "missing command is a failure");
    }
    std::cout << "MCP client: requests, errors, a dying bridge and clean shutdown passed.\n";
}
