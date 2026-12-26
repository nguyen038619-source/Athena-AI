#include "gateway/server/gateway.hpp"
#include <CLI/CLI.hpp>
#include <csignal>
#include <httplib.h>
#include <iostream>
#include <regex>
#include <thread>
#ifndef _WIN32
#include <sys/stat.h>
#endif
using namespace athena;
static volatile std::sig_atomic_t interrupted = 0;
static void signal_handler(int) {
    interrupted = 1;
}
int main(int argc, char **argv) {
    CLI::App app{"ATHENA loopback API gateway"};
    std::string state = ".athena", project = "local", environment = "test";
    int port = 8090;
    bool bootstrap = false;
    app.add_option("--state", state, "Private state directory");
    app.add_option("--project", project)
        ->check(CLI::Validator(
            [](const std::string &v) {
                return std::regex_match(v, std::regex("[A-Za-z0-9_-]{1,64}")) ? "" : "Invalid project";
            },
            "Project identifier"));
    app.add_option("--environment", environment)->check(CLI::IsMember({"test", "live"}));
    app.add_option("--port", port)->check(CLI::Range(1024, 65535));
    app.add_flag("--bootstrap", bootstrap,
                 "Initialize a local administrator once and exit; secret is emitted once");
    app.set_version_flag("--version", "ATHENA gateway 0.1.0");
    CLI11_PARSE(app, argc, argv);
    try {
#ifndef _WIN32
        umask(0077);
#endif
        KeyForge keys(state);
        if (bootstrap) {
            std::cout << keys.bootstrap(project, environment).dump() << '\n';
            return 0;
        }
        UnavailableBackend backend;
        Gateway gateway(keys, backend, project, environment);
        httplib::Server http;
        http.new_task_queue = []() { return new httplib::ThreadPool(4, 16); };
        http.set_payload_max_length(65536);
        http.set_read_timeout(5);
        http.set_write_timeout(5);
        http.set_keep_alive_max_count(10);
        http.set_keep_alive_timeout(2);
        http.set_default_headers({{"Cache-Control", "no-store"}, {"X-Content-Type-Options", "nosniff"}});
        auto handler = [&](const httplib::Request &req, httplib::Response &res) {
            // Reject duplicate security headers and all query strings to avoid ambiguous interpretation.
            if (req.get_header_value_count("Authorization") > 1 ||
                req.get_header_value_count("X-Athena-Project") > 1 ||
                req.get_header_value_count("X-Athena-Environment") > 1 || !req.params.empty()) {
                res.status = 400;
                auto id = "req_" + random_hex(12);
                res.set_header("X-Request-ID", id);
                res.set_content(
                    error("INVALID_REQUEST", "Ambiguous headers or unsupported query parameters.", id).dump(),
                    "application/json");
                return;
            }
            auto response = gateway.handle({req.method, req.path, req.get_header_value("Authorization"),
                                            req.get_header_value("X-Athena-Project"),
                                            req.get_header_value("X-Athena-Environment"),
                                            req.get_header_value("Content-Type"), req.body});
            res.status = response.status;
            res.set_header("X-Request-ID", response.body.value("request_id", ""));
            if (response.status == 429)
                res.set_header("Retry-After", "60");
            res.set_content(response.body.dump(), "application/json");
        };
        http.Get(R"(/.*)", handler);
        http.Post(R"(/.*)", handler);
        http.Delete(R"(/.*)", handler);
        http.set_error_handler([](const httplib::Request &, httplib::Response &res) {
            if (res.get_header_value("Content-Type").find("application/json") != std::string::npos)
                return;
            auto id = "req_" + random_hex(12);
            res.set_header("X-Request-ID", id);
            res.set_content(error(res.status == 413 ? "REQUEST_TOO_LARGE" : "HTTP_ERROR",
                                  "Request rejected by HTTP gateway.", id)
                                .dump(),
                            "application/json");
        });
        http.set_exception_handler([](const httplib::Request &, httplib::Response &res, std::exception_ptr) {
            res.status = 500;
            auto id = "req_" + random_hex(12);
            res.set_header("X-Request-ID", id);
            res.set_content(error("INTERNAL_GATEWAY_ERROR", "Gateway operation failed.", id).dump(),
                            "application/json");
        });
        std::signal(SIGINT, signal_handler);
        std::signal(SIGTERM, signal_handler);
        if (!http.bind_to_port("127.0.0.1", port))
            throw std::runtime_error("Cannot bind local port");
        std::atomic<bool> finished = false;
        std::thread watcher([&] {
            while (!finished) {
                if (interrupted) {
                    http.stop();
                    return;
                }
                std::this_thread::sleep_for(std::chrono::milliseconds(50));
            }
        });
        std::cerr << "ATHENA gateway listening on 127.0.0.1:" << port << " (" << environment << ")\n";
        bool ok = http.listen_after_bind();
        finished = true;
        watcher.join();
        return ok ? 0 : 1;
    } catch (const ApiError &e) {
        std::cerr << error(e.code, e.what(), "").dump() << '\n';
        return 1;
    } catch (const std::exception &) {
        std::cerr << "Gateway initialization failed. Check private state directory and port.\n";
        return 1;
    }
}
