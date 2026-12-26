#pragma once
#include "communication/contracts/contracts.hpp"
#include <string>
namespace athena {
struct ClientConfig {
    std::string endpoint = "http://127.0.0.1:8090", project = "local", environment = "test";
    int timeout = 10;
};
ClientConfig load_config();
void save_config(const ClientConfig &);
std::string client_credential();
void store_client_credential(const std::string &);
void forget_client_credential();
class Client {
  public:
    explicit Client(ClientConfig config = load_config(), std::optional<std::string> token = std::nullopt)
        : config_(std::move(config)), token_(std::move(token)) {}
    Response request(const std::string &method, const std::string &path,
                     const Json &body = Json::object()) const;
    static void validate_endpoint(const std::string &endpoint);

  private:
    ClientConfig config_;
    std::optional<std::string> token_;
};
} // namespace athena
