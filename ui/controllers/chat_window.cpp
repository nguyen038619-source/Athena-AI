#include "chat_window.hpp"
#include "ui/assets.hpp"
#include <RmlUi/Core/ElementUtilities.h>
#include <RmlUi/Core/Elements/ElementFormControl.h>
#include <algorithm>
#include <cctype>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <stdexcept>
namespace fs = std::filesystem;
namespace athena {
namespace {
using Json = nlohmann::json;
std::string safe(const std::string &text) { return Rml::StringUtilities::EncodeRml(text); }
std::string lower(std::string text) {
    std::transform(text.begin(), text.end(), text.begin(), [](unsigned char c) { return char(std::tolower(c)); });
    return text;
}
std::string field(const Json &object, const char *name) {
    auto found = object.find(name);
    return found != object.end() && found->is_string() ? found->get<std::string>() : "";
}
std::string button(const std::string &action, const std::string &label, const std::string &style, const std::string &value = "") {
    return "<button class=\"" + style + "\" do=\"" + action + "\" value=\"" + safe(value) + "\">" + safe(label) + "</button>";
}
std::string code_box(std::string code) {
    while (!code.empty() && code.back() == '\n') code.pop_back();
    return "<div class=\"code\">" + safe(code) + "</div>";
}
// Plain words, with ``` blocks drawn as code.
std::string words(const std::string &text) {
    std::string result;
    size_t at = 0;
    while (at < text.size()) {
        size_t open = text.find("```", at);
        std::string plain = text.substr(at, open == std::string::npos ? open : open - at);
        while (!plain.empty() && plain.back() == '\n') plain.pop_back();
        if (!plain.empty()) result += "<div class=\"words\">" + safe(plain) + "</div>";
        if (open == std::string::npos) break;
        size_t start = text.find('\n', open), close = text.find("```", open + 3);
        if (start == std::string::npos || start > close) start = open + 2;
        result += code_box(text.substr(start + 1, close == std::string::npos ? close : close - start - 1));
        if (close == std::string::npos) break;
        at = close + 3;
        while (at < text.size() && text[at] == '\n') ++at;
    }
    return result;
}
std::string scores(const Json &data) {
    const std::pair<const char *, const char *> names[] = {{"before_training", "Before training"},
        {"athena_round_one", "ATHENA, round one"}, {"athena_round_two", "ATHENA, round two"},
        {"plain_round_one", "Plain, round one"}, {"plain_round_two", "Plain, round two"}};
    std::string result;
    for (auto &[key, name] : names) {
        if (!data.contains(key)) continue;
        int solved = data[key].value("tasks_solved", 0), total = std::max(1, data[key].value("tasks_total", 1));
        result += std::string("<div class=\"score") + (key[0] == 'p' ? " plain" : "") + "\"><div class=\"name\">" + name +
                  "</div><div class=\"track\"><div class=\"fill\" style=\"width:" + std::to_string(solved * 100 / total) +
                  "%;\"></div></div><div class=\"number\">" + std::to_string(solved) + " / " + std::to_string(total) + "</div></div>";
    }
    return result;
}
std::string run_card(const Json &run) {
    const std::string state = field(run, "state"), stage = field(run, "stage"), id = field(run, "run_id");
    const bool training = run.value("training", false), done = state == "completed";
    std::vector<std::string> steps{"Test the student and choose a lesson"};
    if (training) steps.insert(steps.end(), {"Train a new copy of its last layer", "Test it again"});
    size_t now = stage == "training" ? 1 : stage == "final_test" ? 2 : stage == "planned" ? 1 : 0;
    if (done) now = steps.size();
    std::string result = "<div class=\"card-title\">" + std::string(done ? "Finished" : state == "running" ? "Running" : state == "failed" ? "It didn't finish" : "Stopped") +
                         "</div><div class=\"steps\">";
    for (size_t i = 0; i < steps.size(); ++i)
        result += std::string("<div class=\"step") + (i < now ? " done" : i == now && state == "running" ? " now" : "") + "\"><span/><div>" + steps[i] + "</div></div>";
    result += "</div>";
    for (auto key : {"teacher_choice", "second_choice"}) {
        auto choice = run.find(key);
        if (choice == run.end()) continue;
        std::string skills = field(*choice, "focus");
        if (skills == "balanced") skills = "all four skills";
        if (!skills.empty()) result += std::string("<div class=\"note\">") + (key[0] == 's' ? "Second lesson: " : "Lesson chosen: ") + safe(skills) + "</div>";
    }
    if (run.contains("scores")) result += scores(run["scores"]);
    if (!field(run, "log_tail").empty()) {
        std::string tail = field(run, "log_tail");
        while (!tail.empty() && std::isspace((unsigned char)tail.back())) tail.pop_back();
        size_t line = tail.rfind('\n');
        result += "<div class=\"note\">" + safe(line == std::string::npos ? tail : tail.substr(line + 1)) + "</div>";
    }
    if (state == "running") result += "<div class=\"actions\">" + button("stop-run", "Stop", "action", id) + "</div>";
    return result;
}
const std::pair<const char *, const char *> ideas[] = {{"Show my results", "Show my results"}, {"Teach it gradients", "Teach it gradients"}, {"Check some code", "Check my code"}, {"What can you do?", "What can you do?"}};
std::string explain(const std::string &error) {
    static const std::map<std::string, std::string> known{
        {"MODEL_FILE_NOT_FOUND", "One of the model files has moved. Choose it again."},
        {"RUN_NOT_ACTIVE", "That run has already ended."}, {"RUN_NOT_FOUND", "That run's files are gone."},
        {"CHAT_NOT_FOUND", "That chat no longer exists."}, {"ANOTHER_RUN_IS_ACTIVE", "Another run is still going. Wait for it, or stop it first."},
        {"NOTHING_TO_CONFIRM", "That offer has expired. Ask again."}};
    auto found = known.find(error);
    return found != known.end() ? found->second : "That didn't work. Try again. (" + error + ")";
}
} // namespace

ChatWindow::ChatWindow(Rml::Context *context, std::string root) : context_(context), root_(std::move(root)) {
    document = context->LoadDocument(asset_directory + "/documents/chat.rml");
    if (!document) throw std::runtime_error("The chat window could not load");
#ifdef __APPLE__
    document->SetClass("apple", true);
#endif
    for (auto event : {"click", "change", "focus", "blur"}) document->AddEventListener(event, this, true);
    std::ifstream file(settings());
    Json saved = Json::parse(file, nullptr, false);
    if (saved.is_object()) {
        std::error_code ignored;
        if (fs::is_regular_file(field(saved, "teacher"), ignored)) teacher_ = field(saved, "teacher");
        if (fs::is_regular_file(field(saved, "student"), ignored)) student_ = field(saved, "student");
    }
    std::string bulbs, snow;
    const char *colors[] = {"red", "gold", "pine", "gold"};
    for (int i = 0; i < 24; ++i) bulbs += std::string("<div class=\"bulb ") + colors[i % 4] + "\"/>";
    for (int i = 0; i < 26; ++i) {
        int size = 9 + i * 7 % 12;
        snow += "<img class=\"flake\" src=\"../images/flake.tga\" style=\"left:" + std::to_string(i * 37 % 100) + "%; width:" + std::to_string(size) + "dp; height:" +
                std::to_string(size) + "dp; top:" + std::to_string(i * 173 % 640 - 30) + "dp; animation:" + std::to_string(16 + i * 5 % 13) + "s linear-in-out infinite fall;\"/>";
    }
    get("lights")->SetInnerRML(bulbs);
    get("snow")->SetInnerRML(snow);
    std::time_t now = std::time(nullptr);
    std::tm day = *std::localtime(&now);
    std::string season;
    if (day.tm_mon == 11 && day.tm_mday <= 25) season = "Merry Christmas";
    else if (day.tm_mon == 11) {
        int left = 32 - day.tm_mday;
        season = std::to_string(left) + (left == 1 ? " day" : " days") + " until " + std::to_string(day.tm_year + 1901);
    } else if (day.tm_mon == 0 && day.tm_mday <= 7) season = "Happy New Year " + std::to_string(day.tm_year + 1900);
    get("season")->SetInnerRML(season);
    document->Show();
    connect();
    draw();
    draw_list();
    get("message")->Focus();
}
ChatWindow::~ChatWindow() {
    client_.reset();
    for (auto event : {"click", "change", "focus", "blur"}) document->RemoveEventListener(event, this, true);
}
void ChatWindow::connect() {
    client_.reset();
    pending_.clear();
    waiting_ = running_ = broken_ = false;
    std::vector<std::string> command;
    if (auto test = std::getenv("ATHENA_TEST_BRIDGE")) command = {find_python(), test, teacher_, student_};
    else command = bridge_command(find_python(), teacher_, student_);
    client_ = std::make_unique<McpClient>(command, root_);
    ask("bridge_status", Json::object(), "status");
    ask("list_chats", Json::object(), "list");
    if (recorded_.is_null()) ask("recorded_results", Json::object(), "recorded");
}
void ChatWindow::save() {
    std::error_code ignored;
    fs::create_directories(root_ + "/.athena", ignored);
    std::ofstream file(settings());
    file << Json{{"teacher", teacher_}, {"student", student_}}.dump(1) << '\n';
    if (!file) notice("I couldn't save your model choice, so you'll need to pick it again next time.");
}
void ChatWindow::ask(const std::string &tool, Json arguments, const std::string &kind) {
    pending_[client_->request(tool, std::move(arguments))] = {kind, chat_, view_};
}
void ChatWindow::tick() {
    if (client_) {
        for (auto &reply : client_->poll()) received(reply);
        if (client_->failed() && !broken_) {
            broken_ = true;
            waiting_ = running_ = false;
            pending_.clear();
            if (!sent_.empty()) { set_message(sent_); sent_.clear(); }
            draw();
            draw_composer();
            notice("ATHENA couldn't start. It needs Python 3.11 or newer and the project folder. Click \u201cReconnect\u201d at the bottom left to try again.");
        }
    }
    if (picker_.valid() && picker_.wait_for(std::chrono::seconds(0)) == std::future_status::ready) {
        std::string path = picker_.get();
        if (!path.empty()) use_file(picking_, path);
    }
    auto id = running_id();
    if (!id.empty() && pending_.empty() && !broken_ && Clock::now() > poll_) {
        poll_ = Clock::now() + std::chrono::milliseconds(1500);
        ask("run_status", {{"run_id", id}}, "run");
    }
    if (resize_) { // The box grows with the text, up to about eight lines.
        resize_ = false;
        auto box = get("message");
        const float unit = context_->GetDensityIndependentPixelRatio();
        box->SetProperty("height", "24dp");
        context_->Update();
        float height = std::clamp(box->GetScrollHeight() / unit, 24.f, 190.f);
        box->SetProperty("height", std::to_string(int(height + .9f)) + "dp");
    }
    if (scroll_ > 0) {
        --scroll_;
        context_->Update();
        get("thread")->SetScrollTop(get("thread")->GetScrollHeight());
    }
    context_->RequestNextUpdate(pending_.empty() && !picker_.valid() ? .4 : .03);
}
void ChatWindow::received(const McpReply &reply) {
    auto found = pending_.find(reply.id);
    if (found == pending_.end()) return;
    const Pending request = found->second;
    pending_.erase(found);
    const bool here = request.view == view_;
    const Json &data = reply.data;
    if (request.kind == "chat" || request.kind == "confirm") waiting_ = false;
    if (!reply.ok) {
        if (request.kind == "run") { // Its files are gone, so stop asking.
            for (auto &message : messages_) if (message.contains("run") && field(message["run"], "state") == "running") message["run"]["state"] = "stopped";
        } else if (request.kind == "chat") {
            if (here) {
                if (!messages_.empty()) messages_.erase(messages_.size() - 1);
                if (message().empty()) set_message(sent_);
            }
            sent_.clear();
        } else if (request.kind == "open" && here) { act("new"); ask("list_chats", Json::object(), "list"); }
        draw();
        draw_composer();
        if (request.kind != "run") notice(explain(reply.error));
        return;
    }
    if (request.kind == "recorded") {
        recorded_ = data;
        draw();
    } else if (request.kind == "status") {
        status_ = data;
        draw();
        const bool ready = data.contains("teacher") && data["teacher"].is_string() && data["student"].is_string();
        get("dot")->SetClassNames(ready ? "good" : "");
        get("models-text")->SetInnerRML(ready ? "Models connected" : "Connect your models");
    } else if (request.kind == "list") {
        chats_ = data.value("chats", Json::array());
        listed_ = true;
        draw_list();
    } else if (request.kind == "chat" || request.kind == "confirm") {
        sent_.clear();
        const std::string id = field(data, "chat_id");
        Json message = data;
        message["role"] = "assistant";
        if (here) {
            if (chat_.empty()) chat_ = id;
            add(message);
        } else if (auto old = opened_.find(id.empty() ? request.chat : id); old != opened_.end()) opened_.erase(old);
        ask("list_chats", Json::object(), "list");
    } else if (request.kind == "open") {
        if (!here) return;
        messages_ = data.value("messages", Json::array());
        opened_[chat_] = messages_;
        scroll_ = 2;
        draw();
    } else if (request.kind == "run" || request.kind == "stop") {
        bool changed = false;
        for (auto &message : messages_)
            if (message.contains("run") && field(message["run"], "run_id") == field(data, "run_id") && message["run"] != data) { message["run"] = data; changed = true; }
        if (changed && here) draw();
    } else if (request.kind == "delete") ask("list_chats", Json::object(), "list");
    draw_composer();
}
std::string ChatWindow::running_id() const {
    for (auto message = messages_.rbegin(); message != messages_.rend(); ++message)
        if (message->contains("run") && field((*message)["run"], "state") == "running") return field((*message)["run"], "run_id");
    return "";
}
std::string ChatWindow::message() const { return static_cast<Rml::ElementFormControl *>(get("message"))->GetValue(); }
void ChatWindow::set_message(const std::string &text) {
    static_cast<Rml::ElementFormControl *>(get("message"))->SetValue(text);
    resize_ = true;
    draw_composer();
}
void ChatWindow::notice(const std::string &text) {
    get("notice")->SetInnerRML(safe(text));
    get("notice")->SetProperty("display", text.empty() ? "none" : "block");
}
void ChatWindow::send() {
    std::string text = message();
    text.erase(0, std::min(text.size(), text.find_first_not_of(" \r\n\t")));
    while (!text.empty() && std::isspace((unsigned char)text.back())) text.pop_back();
    if (text.empty() || waiting_ || broken_) return;
    notice("");
    waiting_ = true;
    sent_ = text;
    Json arguments{{"message", text}};
    if (!chat_.empty()) arguments["chat_id"] = chat_;
    add({{"role", "user"}, {"text", text}});
    ask("chat", arguments, "chat");
    set_message("");
}
void ChatWindow::stop_waiting() { // Ends a slow answer by restarting the bridge. Never offered while a run is going.
    std::string text = sent_;
    sent_.clear();
    connect();
    if (!messages_.empty() && field(messages_.back(), "role") == "user") messages_.erase(messages_.size() - 1);
    if (message().empty()) set_message(text);
    draw();
    draw_composer();
}
void ChatWindow::add(Json message) {
    messages_.push_back(std::move(message));
    if (!chat_.empty()) opened_[chat_] = messages_;
    draw();
    scroll_ = 2;
}
void ChatWindow::show(const std::string &id) {
    if (id == chat_ && !id.empty() && !messages_.empty()) return;
    if (!chat_.empty() && !waiting_) opened_[chat_] = messages_;
    ++view_;
    chat_ = id;
    messages_ = Json::array();
    notice("");
    if (!id.empty()) {
        if (auto old = opened_.find(id); old != opened_.end()) { messages_ = old->second; scroll_ = 2; }
        ask("open_chat", {{"chat_id", id}}, "open");
    }
    draw();
    draw_list();
    draw_composer();
    get("message")->Focus();
}
void ChatWindow::act(const std::string &action, const std::string &value) {
    if (action != "delete" && !sure_.empty()) { sure_.clear(); draw_list(); }
    if (action == "new") show("");
    else if (action == "open") show(value);
    else if (action == "send") { if (waiting_) { if (running_id().empty()) stop_waiting(); } else send(); }
    else if (action == "idea") { set_message(value); send(); get("message")->Focus(); }
    else if (action == "delete") {
        if (sure_ != value) { sure_ = value; draw_list(); return; }
        sure_.clear();
        opened_.erase(value);
        ask("delete_chat", {{"chat_id", value}}, "delete");
        if (value == chat_) { chat_.clear(); show(""); }
    } else if (action == "models") {
        if (broken_) { notice(""); connect(); draw_composer(); }
        else if (!waiting_) { set_message("Choose model files"); send(); }
    } else if (action == "pick" && !picker_.valid()) {
        picking_ = value;
        std::string prompt = value == "teacher" ? "Choose the 7B teacher model" : "Choose the 0.5B student model";
        picker_ = std::async(std::launch::async, [prompt] { return choose_file(prompt); });
    } else if (action == "confirm" && !waiting_) {
        waiting_ = true;
        ask("confirm_training", {{"chat_id", chat_}}, "confirm");
        draw();
        draw_composer();
    } else if (action == "decline" && !messages_.empty()) { messages_.back()["declined"] = true; draw(); }
    else if (action == "stop-run") ask("stop_run", {{"run_id", value}}, "stop");
    else if (action == "copy") {
        size_t index = std::stoul(value);
        if (index < messages_.size()) {
            std::string text = field(messages_[index], "text"), code = field(messages_[index], "code");
            Rml::GetSystemInterface()->SetClipboardText(code.empty() ? text : text + "\n\n" + code);
            if (auto element = get("copy-" + value)) element->SetInnerRML("Copied");
        }
    }
}
void ChatWindow::use_file(const std::string &which, const std::string &path) {
    if (lower(fs::path(path).extension().string()) != ".gguf") { notice("That isn't a model file. ATHENA needs a file ending in .gguf."); return; }
    if (waiting_ || !running_id().empty()) { notice("Wait for this to finish, then choose the file again."); return; }
    (which == "teacher" ? teacher_ : student_) = path;
    notice("");
    save();
    connect();
    draw();
}
void ChatWindow::drop(const std::string &path) {
    const std::string name = lower(fs::path(path).filename().string());
    if (name.find("0.5b") != std::string::npos) use_file("student", path);
    else if (name.find("7b") != std::string::npos) use_file("teacher", path);
    else use_file(teacher_.empty() ? "teacher" : "student", path);
}
bool ChatWindow::key(Rml::Input::KeyIdentifier key, int modifiers) {
    const bool command = modifiers & (Rml::Input::KM_CTRL | Rml::Input::KM_META);
    if (command && key == Rml::Input::KI_N) { act("new"); return false; }
    if (command && key == Rml::Input::KI_K) { get("search")->Focus(); return false; }
#ifdef __APPLE__ // The toolkit's text boxes only know Ctrl for select all, copy, paste and cut.
    if ((modifiers & Rml::Input::KM_META) && !(modifiers & Rml::Input::KM_CTRL) &&
        (key == Rml::Input::KI_A || key == Rml::Input::KI_C || key == Rml::Input::KI_V || key == Rml::Input::KI_X)) {
        context_->ProcessKeyDown(key, (modifiers & ~Rml::Input::KM_META) | Rml::Input::KM_CTRL);
        return false;
    }
#endif
    auto focus = context_->GetFocusElement();
    const bool typing = focus && (focus->GetId() == "message" || focus->GetId() == "search");
    if (!typing && !command && key >= Rml::Input::KI_0 && key <= Rml::Input::KI_Z) { get("message")->Focus(); return true; }
    if (!focus) return true;
    if (key == Rml::Input::KI_ESCAPE) {
        static_cast<Rml::ElementFormControl *>(get("search"))->SetValue("");
        sure_.clear();
        draw_list();
        get("message")->Focus();
        return false;
    }
    if ((key == Rml::Input::KI_RETURN || key == Rml::Input::KI_NUMPADENTER)) {
        if (focus->GetId() == "message" && !(modifiers & Rml::Input::KM_SHIFT)) { send(); return false; }
        if (focus->HasAttribute("do")) { focus->Click(); return false; }
    }
    return true;
}
void ChatWindow::ProcessEvent(Rml::Event &event) {
    auto target = event.GetTargetElement();
    const std::string id = target->GetId();
    if (event == "click") {
        for (auto element = target; element; element = element->GetParentNode())
            if (element->HasAttribute("do")) {
                // Copy first: the action may redraw and remove this element.
                const std::string action = element->GetAttribute<Rml::String>("do", ""), value = element->GetAttribute<Rml::String>("value", "");
                act(action, value);
                get("message")->Focus(); // Typing always works after a click.
                return;
            }
        if (id != "search" && id != "message") get("message")->Focus();
    } else if (event == "change") {
        if (id == "message") { resize_ = true; draw_composer(); }
        else if (id == "search") draw_list();
    } else if (id == "message") get("composer")->SetClass("active", event == "focus");
}
void ChatWindow::draw_composer() {
    const bool stop = waiting_ && running_id().empty(), empty = message().find_first_not_of(" \r\n\t") == std::string::npos;
    get("message-hint")->SetProperty("display", message().empty() ? "block" : "none");
    get("send")->SetClass("off", !stop && (empty || waiting_ || broken_));
    get("send")->GetFirstChild()->SetAttribute("src", stop ? "../images/stop.tga" : "../images/send.tga");
    if (broken_) { get("dot")->SetClassNames("bad"); get("models-text")->SetInnerRML("Reconnect"); }
}
void ChatWindow::draw_list() {
    const std::string search = static_cast<Rml::ElementFormControl *>(get("search"))->GetValue(), wanted = lower(search);
    get("search-hint")->SetProperty("display", search.empty() ? "block" : "none");
    std::string rows, title = "New chat";
    int shown = 0;
    for (auto &chat : chats_) {
        const std::string id = field(chat, "chat_id"), name = field(chat, "title");
        if (id == chat_) title = name;
        if (!wanted.empty() && lower(name).find(wanted) == std::string::npos) continue;
        rows += "<div class=\"chat" + std::string(id == chat_ ? " open" : "") + "\" do=\"open\" value=\"" + safe(id) + "\">" + safe(name) +
                "<button id=\"delete-" + std::to_string(shown++) + "\" class=\"remove" + (id == sure_ ? " sure\"" : "\"") + " do=\"delete\" value=\"" + safe(id) + "\">" +
                (id == sure_ ? "Delete?" : "<img src=\"../images/close.tga\"/>") + "</button></div>";
    }
    if (rows.empty() && listed_) rows = std::string("<div class=\"none\">") + (wanted.empty() ? "Your chats will show up here." : "No chats match.") + "</div>";
    get("chats")->SetInnerRML(rows);
    get("title")->SetInnerRML(safe(title));
}
// Every number and state here comes from the bridge; nothing is typed in by hand.
std::string ChatWindow::terminal() const {
    auto box = [](int x, int y, int width, const char *name, bool used) {
        return "<div class=\"box" + std::string(used ? "" : " idle") + "\" style=\"left:" + std::to_string(x) + "dp; top:" + std::to_string(y) + "dp; width:" + std::to_string(width) + "dp;\">" + name + "</div>";
    };
    auto wire = [](int x, int y, int width, int height) {
        return "<div class=\"wire\" style=\"left:" + std::to_string(x) + "dp; top:" + std::to_string(y) + "dp; width:" + std::to_string(width) + "dp; height:" + std::to_string(height) + "dp;\"/>";
    };
    auto text = [](int x, int y, const std::string &words) { return "<div style=\"left:" + std::to_string(x) + "dp; top:" + std::to_string(y) + "dp;\">" + words + "</div>"; };
    auto line = [](const std::string &name, const std::string &value, const char *style) {
        return "<div class=\"line\"><div class=\"first\">" + name + "</div><div class=\"" + style + "\">" + safe(value) + "</div></div>";
    };
    std::string result = "<div id=\"terminal\"><div class=\"bar\">Terminal</div><div class=\"screen\"><div class=\"art\"><img src=\"../images/bishop.tga\"/><div class=\"flow\">";
    result += text(0, 0, "<strong>A T H E N A</strong>") + "<div class=\"dim\" style=\"left:96dp; top:0dp;\">We teach AI models what to learn next.</div>";
    result += box(0, 28, 112, "GitHub crawler", false) + box(142, 28, 78, "Evaluate", true) + box(250, 28, 70, "Lessons", true) + box(350, 28, 84, "Fine-tune", true);
    for (int x : {117, 225, 325}) result += wire(x, 41, 18, 1) + text(x + 13, 32, "&gt;");
    result += box(0, 80, 116, "Hardware Palace", false) + box(250, 80, 84, "Impression", false);
    result += wire(392, 54, 1, 39) + wire(341, 93, 52, 1) + text(338, 84, "&lt;") + wire(181, 93, 64, 1) + wire(181, 60, 1, 34) + text(178, 56, "^");
    result += "<div class=\"key\" style=\"left:0dp; top:123dp;\"/>" + text(14, 118, "used in our recorded run") + "<div class=\"key idle\" style=\"left:200dp; top:123dp;\"/>" + text(214, 118, "built, not used in this run") + "</div></div>";
    if (status_.is_object()) {
        const std::string teacher = field(status_, "teacher"), student = field(status_, "student");
        const bool ready = !teacher.empty() && !student.empty();
        result += "<div class=\"gap\"/>" + line("teacher model", teacher.empty() ? "not connected" : teacher, teacher.empty() ? "wait" : "good") +
                  line("student model", student.empty() ? "not connected" : student, student.empty() ? "wait" : "good") +
                  line("training", ready ? "ready, waits for your OK" : "needs both models", ready ? "good" : "wait") + line("API key", "not needed", "good");
    }
    if (recorded_.is_object()) {
        result += "<div class=\"gap\"/><div><span class=\"good\">$</span> python3 -m training_lab results</div><div class=\"long\">Goal: " + safe(field(recorded_, "goal")) + "</div><div class=\"gap\"/><div>Test tasks solved</div>";
        for (auto key : {"before_training", "athena_round_one", "plain_round_one", "athena_round_two", "plain_round_two"}) {
            if (!recorded_["scores"].contains(key)) continue;
            const Json &score = recorded_["scores"][key];
            const int solved = score.value("tasks_solved", 0), total = std::max(1, score.value("tasks_total", 1));
            std::string name = key;
            std::replace(name.begin(), name.end(), '_', ' ');
            result += "<div class=\"line\"><div class=\"first\">" + name + "</div><div class=\"meter\"><div style=\"width:" + std::to_string(solved * 100 / total) + "%;\"/></div><div>" + std::to_string(solved) + "/" + std::to_string(total) + "</div></div>";
        }
        result += "<div class=\"gap\"/><div class=\"long\">" + safe(field(recorded_, "limits")) + "</div>";
    }
    return result + "<div class=\"gap\"/><div class=\"line\"><div class=\"good\">$</div><div class=\"cursor\"/></div></div></div>";
}
std::string ChatWindow::model_card() const {
    std::string result;
    for (auto which : {"teacher", "student"}) {
        const std::string &path = which[0] == 't' ? teacher_ : student_;
        result += std::string("<div class=\"file\"><div class=\"about\"><div class=\"label\">") + (which[0] == 't' ? "Teacher, 7B" : "Student, 0.5B") + "</div><div class=\"value\">" +
                  (path.empty() ? "Not chosen" : safe(fs::path(path).filename().string())) + "</div></div>" + button("pick", path.empty() ? "Choose file" : "Change", "action", which) + "</div>";
    }
    return result + "<div class=\"note\">The files stay on this computer. No API key needed.</div>";
}
std::string ChatWindow::card(size_t index) const {
    const Json &message = messages_[index];
    const std::string kind = field(message, "card");
    std::string inside;
    if (kind == "results" && message.contains("scores")) inside = "<div class=\"card-title\">Test tasks solved</div>" + scores(message["scores"]) + "<div class=\"note\">" + safe(field(message, "note")) + "</div>";
    else if (kind == "models") inside = model_card();
    else if (message.contains("run")) inside = run_card(message["run"]);
    else if (kind == "confirm" && index + 1 == messages_.size() && !waiting_ && !message.value("declined", false))
        return "<div class=\"actions\">" + button("confirm", "Start training", "action main") + button("decline", "Not now", "action") + "</div>";
    return inside.empty() ? "" : "<div class=\"card\">" + inside + "</div>";
}
std::string ChatWindow::row(size_t index, bool fresh) const {
    const Json &message = messages_[index];
    const std::string text = field(message, "text"), number = std::to_string(index), appear = fresh ? " new" : "";
    if (field(message, "role") == "user") {
        // The toolkit cannot shrink a box around pre-wrapped text, so measure the longest line.
        float width = 0;
        std::istringstream lines(text);
        for (std::string line; std::getline(lines, line);) width = std::max(width, float(Rml::ElementUtilities::GetStringWidth(get("column"), line)));
        const std::string style = text.find("```") != std::string::npos ? "width:78%;" : "width:" + std::to_string(int(width) + 3) + "px;";
        return "<div class=\"row user" + appear + "\"><div class=\"bubble\" style=\"" + style + "\">" + words(text) + "</div></div>";
    }
    std::string code = field(message, "code");
    return "<div class=\"row" + appear + "\">" + words(text) + (code.empty() ? "" : code_box(code)) + card(index) +
           "<button class=\"copy\" id=\"copy-" + number + "\" do=\"copy\" value=\"" + number + "\">Copy</button></div>";
}
void ChatWindow::draw() {
    const bool welcome = messages_.empty() && chat_.empty();
    std::string rows;
    if (welcome) {
        rows = "<div id=\"welcome\"><h1>What should your model learn next?</h1>" + terminal() + "<div id=\"ideas\">";
        for (auto &idea : ideas) rows += button("idea", idea.first, "idea", idea.second);
        rows += "</div></div>";
    }
    for (size_t i = 0; i < messages_.size(); ++i) rows += row(i, scroll_ == 0 && i + 1 == messages_.size());
    if (waiting_ && !messages_.empty()) rows += "<div class=\"row\"><div class=\"thinking\"><div class=\"red\"/><div class=\"gold\"/><div class=\"pine\"/></div></div>";
    get("column")->SetInnerRML(rows);
    get("column")->SetClass("home", welcome);
    get("snow")->SetProperty("display", welcome ? "block" : "none");
    get("lights")->SetClass("lively", welcome);
}
} // namespace athena
