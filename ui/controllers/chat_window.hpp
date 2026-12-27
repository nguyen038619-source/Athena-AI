#pragma once
#include "ui/mcp/client.hpp"
#include <RmlUi/Core.h>
#include <chrono>
#include <future>
#include <map>
#include <memory>
#include <string>
#include <vector>
namespace athena {
// One chat window. Everything it shows or starts goes through the local MCP bridge.
class ChatWindow : public Rml::EventListener {
  public:
    ChatWindow(Rml::Context *context, std::string root);
    ~ChatWindow() override;
    void ProcessEvent(Rml::Event &event) override;
    bool key(Rml::Input::KeyIdentifier key, int modifiers); // false when the key was used
    void drop(const std::string &path);
    void tick();
    void act(const std::string &action, const std::string &value = "");
    bool idle() const { return pending_.empty(); }
    const nlohmann::json &messages() const { return messages_; }
    const nlohmann::json &chats() const { return chats_; }
    Rml::ElementDocument *document{};

  private:
    using Json = nlohmann::json;
    using Clock = std::chrono::steady_clock;
    struct Pending {
        std::string kind, chat;
        int view;
    };
    Rml::Context *context_;
    std::string root_, teacher_, student_, chat_, sure_, picking_, sent_;
    std::unique_ptr<McpClient> client_;
    std::map<int, Pending> pending_;
    std::map<std::string, Json> opened_;
    Json recorded_, status_;
    Json messages_ = Json::array(), chats_ = Json::array();
    std::future<std::string> picker_;
    Clock::time_point poll_{};
    int view_ = 0, scroll_ = 0;
    bool waiting_ = false, running_ = false, resize_ = true, broken_ = false, listed_ = false;

    Rml::Element *get(const std::string &id) const { return document->GetElementById(id); }
    std::string settings() const { return root_ + "/.athena/app.json"; }
    void connect();
    void save();
    void ask(const std::string &tool, Json arguments, const std::string &kind);
    void received(const McpReply &reply);
    void send();
    void stop_waiting();
    void show(const std::string &id);
    void add(Json message);
    void draw();
    void draw_list();
    void draw_composer();
    std::string row(size_t index, bool fresh) const;
    std::string card(size_t index) const;
    std::string model_card() const;
    std::string terminal() const;
    void set_message(const std::string &text);
    std::string message() const;
    void notice(const std::string &text);
    void use_file(const std::string &which, const std::string &path);
    std::string running_id() const;
};
} // namespace athena
