#pragma once
#include "ui/controllers/chat_window.hpp"
#include <GLFW/glfw3.h>
#include <RmlUi/Core/Elements/ElementFormControl.h>
#include <chrono>
#include <fstream>
#include <functional>
#include <iostream>
#include <sstream>
namespace athena {
// Plays a script of real pointer and keyboard input, one line per step:
//   click ID | click-text WORDS | type WORDS | key enter|escape|backspace|select-all | see WORDS | typed WORDS (exactly what the box holds) | gone WORDS | wide WORDS (not squashed) | drop PATH | size WIDTH HEIGHT | shot PATH | wait MS
class SelfTest {
  public:
    SelfTest(ChatWindow &window, Rml::Context *context, const std::string &path, std::function<void(const std::string &)> capture)
        : window_(window), context_(context), capture_(std::move(capture)) {
        std::ifstream file(path);
        for (std::string line; std::getline(file, line);)
            if (!line.empty() && line[0] != '#') steps_.push_back(line);
        if (steps_.empty()) fail("The test script is empty");
    }
    bool failed() const { return failed_; }
    bool step() { // false when finished
        if (failed_) return false;
        if (at_ == steps_.size()) {
            std::cout << "Desktop self-test passed: " << steps_.size() << " steps.\n";
            return false;
        }
        const auto now = Clock::now();
        if (now < ready_) return true;
        const std::string line = steps_[at_];
        const size_t space = line.find(' ');
        const std::string verb = line.substr(0, space), rest = space == std::string::npos ? "" : line.substr(space + 1);
        bool done = true;
        if (verb == "wait") { ready_ = now + std::chrono::milliseconds(std::stoi(rest)); }
        else if (verb == "see") done = visible(rest);
        else if (verb == "wide") { auto element = find(window_.document, rest); done = element && element->GetClientWidth() > element->GetClientHeight(); }
        else if (verb == "typed") done = static_cast<Rml::ElementFormControl *>(window_.document->GetElementById("message"))->GetValue() == rest;
        else if (verb == "gone") done = !visible(rest);
        else if (verb == "click") done = click(window_.document->GetElementById(rest));
        else if (verb == "click-text") done = click(find(window_.document, rest));
        else if (verb == "hover-text") done = point(find(window_.document, rest));
        else if (verb == "type") context_->ProcessTextInput(rest);
        else if (verb == "key") press(rest);
        else if (verb == "size") { int w = 0, h = 0; std::istringstream(rest) >> w >> h; glfwSetWindowSize(glfwGetCurrentContext(), w, h); glfwGetFramebufferSize(glfwGetCurrentContext(), &w, &h); context_->SetDimensions({w, h}); }
        else if (verb == "drop") window_.drop(rest);
        else if (verb == "shot") capture_(rest);
        else fail("Unknown step");
        if (done) { ++at_; started_ = now; if (verb != "wait") ready_ = now + std::chrono::milliseconds(60); }
        else if (now - started_ > std::chrono::seconds(15)) fail("Timed out");
        return !failed_;
    }

  private:
    using Clock = std::chrono::steady_clock;
    ChatWindow &window_;
    Rml::Context *context_;
    std::function<void(const std::string &)> capture_;
    std::vector<std::string> steps_;
    size_t at_ = 0;
    bool failed_ = false;
    Clock::time_point started_ = Clock::now(), ready_{};
    void fail(const std::string &why) {
        std::cerr << why << (at_ < steps_.size() ? ": " + steps_[at_] : "") << '\n';
        failed_ = true;
    }
    static std::string text(Rml::Element *element) {
        if (auto node = rmlui_dynamic_cast<Rml::ElementText *>(element)) return node->GetText();
        if (!element->IsVisible()) return ""; // Hidden words don't count.
        std::string all;
        for (int i = 0; i < element->GetNumChildren(); ++i) all += text(element->GetChild(i));
        return all;
    }
    // The smallest visible element whose words contain the wanted ones.
    static Rml::Element *find(Rml::Element *element, const std::string &wanted) {
        if (!element->IsVisible(true) || text(element).find(wanted) == std::string::npos) return nullptr;
        for (int i = element->GetNumChildren() - 1; i >= 0; --i)
            if (auto child = find(element->GetChild(i), wanted); child && !rmlui_dynamic_cast<Rml::ElementText *>(child)) return child;
        return element;
    }
    bool visible(const std::string &words) { return find(window_.document, words) != nullptr; }
    bool point(Rml::Element *element) {
        if (!element) return false;
        auto spot = element->GetAbsoluteOffset(Rml::BoxArea::Border) + element->GetBox().GetSize(Rml::BoxArea::Border) * .5f;
        context_->ProcessMouseMove(int(spot.x), int(spot.y), 0);
        auto hit = context_->GetHoverElement();
        while (hit && hit != element) hit = hit->GetParentNode();
        return hit != nullptr; // Covered or off screen counts as not clickable.
    }
    bool click(Rml::Element *element) {
        if (!point(element)) return false;
        context_->ProcessMouseButtonDown(0, 0);
        context_->ProcessMouseButtonUp(0, 0);
        return true;
    }
    void press(const std::string &name) {
        using namespace Rml::Input;
        const KeyIdentifier key = name == "enter" || name == "shift-enter" ? KI_RETURN : name == "escape" ? KI_ESCAPE : name == "new" ? KI_N : name == "search" ? KI_K : name == "select-all" ? KI_A : KI_BACK;
        const int modifiers = name == "shift-enter" ? KM_SHIFT : name == "new" || name == "search" || name == "select-all" ? KM_META : 0;
        if (name == "select-all") { context_->ProcessKeyDown(key, KM_CTRL); return; }
        if (!window_.key(key, modifiers)) return;
        context_->ProcessKeyDown(key, modifiers);
        if (key == KI_RETURN) context_->ProcessTextInput('\n');
        context_->ProcessKeyUp(key, modifiers);
    }
};
} // namespace athena
