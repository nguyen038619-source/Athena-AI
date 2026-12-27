#pragma once
#include "communication/client/client.hpp"
#include <RmlUi/Core.h>
#include <future>
#include <string>
#include <chrono>
namespace athena {
class Workspace : public Rml::EventListener {
  public:
    explicit Workspace(Rml::Context *context);
    ~Workspace();
    void ProcessEvent(Rml::Event &event) override;
    void navigate(const std::string &page);
    void tick();
    void action(const std::string &action);
    void self_test();
    Rml::ElementDocument *document{};

  private:
    Rml::Context *context_;
    Rml::DataModelHandle model_;
    Rml::String title_ = "Overview", status_ = "Gateway disconnected";
    std::string page_ = "overview";
    ClientConfig config_;
    struct Completed {
        Response response;
        std::string purpose, page, method, path;
    };
    std::future<Completed> pending_;
    std::string secret_, last_example_;
    Json history_ = Json::array();
    std::optional<size_t> credential_count_;
    std::string lab_run_, lab_plan_id_, lab_plan_hash_;
    std::string lab_study_, lab_study_hash_, lab_study_adapter_;
    unsigned long long lab_cursor_ = 0;
    Json lab_events_ = Json::array();
    bool lab_fetch_events_ = false;
    std::chrono::steady_clock::time_point lab_poll_{};
    void lab_response(const Completed &);
    void send(std::string method, std::string path, Json body = Json::object(),
              std::string purpose = "request");
    void text(const std::string &id, const std::string &value);
    std::string value(const std::string &id) const;
    void notice(const std::string &message);
    void update_overview();
    void clear_secret();
};
} // namespace athena
