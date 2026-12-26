#pragma once
#include "communication/backend_bridge/backend.hpp"
#include "keyforge/keyforge.hpp"
#include <atomic>
#include <mutex>
namespace athena {
struct GatewayRequest {
    std::string method, path, authorization, project, environment, content_type;
    std::string body;
};
class Gateway {
  public:
    Gateway(KeyForge &keys, IDataIntelligenceBackend &backend, std::string project = "local",
            std::string environment = "test")
        : keys_(keys), backend_(backend), project_(std::move(project)), environment_(std::move(environment)) {
    }
    Response handle(const GatewayRequest &request);

  private:
    KeyForge &keys_;
    IDataIntelligenceBackend &backend_;
    std::string project_, environment_;
    std::atomic<unsigned long long> requests_{0};
    std::mutex history_mutex_;
    Json history_ = Json::array();
    Response route(const GatewayRequest &, const std::string &request_id);
};
} // namespace athena
