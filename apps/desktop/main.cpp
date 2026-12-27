#include "ui/assets.hpp"
#include "apps/desktop/self_test.hpp"
#include "ui/controllers/chat_window.hpp"
#include "ui/platform/window.hpp"
#include <RmlUi/Core.h>
#include <RmlUi_Backend.h>
#include <fstream>
#include <iostream>
#include <memory>
#include <string>
#include <vector>
#define GLFW_INCLUDE_NONE
#include <GLFW/glfw3.h>
void capture(const std::string &path) {
    auto window = glfwGetCurrentContext();
    int width, height;
    glfwGetFramebufferSize(window, &width, &height);
    using Read = void (*)(int, int, int, int, unsigned int, unsigned int, void *);
    using Pack = void (*)(unsigned int, int);
    using ReadBuffer = void (*)(unsigned int);
    auto read = reinterpret_cast<Read>(glfwGetProcAddress("glReadPixels"));
    auto pack = reinterpret_cast<Pack>(glfwGetProcAddress("glPixelStorei"));
    auto read_buffer = reinterpret_cast<ReadBuffer>(glfwGetProcAddress("glReadBuffer"));
    read_buffer(0x0404);
    pack(0x0D05, 1);
    std::vector<unsigned char> pixels(width * height * 3);
    read(0, 0, width, height, 0x1907, 0x1401, pixels.data());
    std::ofstream out(path, std::ios::binary);
    out << "P6\n" << width << ' ' << height << "\n255\n";
    for (int y = height - 1; y >= 0; --y)
        out.write(reinterpret_cast<char *>(pixels.data() + y * width * 3), width * 3);
    if (!out)
        throw std::runtime_error("Screenshot write failed");
}
static athena::ChatWindow *window_controller = nullptr;
static bool shortcuts(Rml::Context *, Rml::Input::KeyIdentifier key, int modifiers, float, bool priority) {
    return !priority || !window_controller || window_controller->key(key, modifiers);
}
int main(int argc, char **argv) {
    athena::locate_assets(argv[0]);
    int frames = 0;
    std::string screenshot, script;
    for (int i = 1; i + 1 < argc; ++i) {
        const std::string arg = argv[i];
        if (arg == "--smoke-frames") frames = std::stoi(argv[++i]);
        else if (arg == "--capture") screenshot = argv[++i];
        else if (arg == "--self-test") script = argv[++i];
    }
    if (!Backend::Initialize("ATHENA", 1240, 820, true)) return 1;
    Rml::SetSystemInterface(Backend::GetSystemInterface());
    Rml::SetRenderInterface(Backend::GetRenderInterface());
    int result = 0;
    if (!Rml::Initialise()) {
        Backend::Shutdown();
        return 1;
    }
    try {
        if (!Rml::LoadFontFace(athena::asset_directory + "/fonts/LatoLatin-Regular.ttf")) throw std::runtime_error("Font loading failed");
        Rml::LoadFontFace(athena::asset_directory + "/fonts/LatoLatin-Bold.ttf");
#ifdef __APPLE__
        Rml::LoadFontFace("/System/Library/Fonts/Menlo.ttc");
        Rml::LoadFontFace("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", true); // Letters Lato lacks.
#endif
        auto *context = Rml::CreateContext("athena", {1240, 820});
        if (!context) throw std::runtime_error("Context creation failed");
        auto *window = glfwGetCurrentContext();
        glfwSetWindowSizeLimits(window, 820, 560, GLFW_DONT_CARE, GLFW_DONT_CARE);
        glfwSetDropCallback(window, [](GLFWwindow *, int count, const char **paths) {
            for (int i = 0; i < count && window_controller; ++i) window_controller->drop(paths[i]);
        });
        const std::string root = athena::find_project(argv[0]);
        {
            athena::ChatWindow controller(context, root);
            window_controller = &controller;
            athena::merge_title_bar(window, [context, window, &controller](float x, float y) {
                float scale = 1;
                glfwGetWindowContentScale(window, &scale, nullptr);
                return controller.press({x * scale, y * scale});
            });
            std::unique_ptr<athena::SelfTest> test;
            if (!script.empty()) test = std::make_unique<athena::SelfTest>(controller, context, script, capture);
            int rendered = 0;
            while (Backend::ProcessEvents(context, shortcuts, !test && !frames)) {
                controller.tick();
                context->Update();
                Backend::BeginFrame();
                context->Render();
                Backend::PresentFrame();
                if (test && !test->step()) { result = test->failed(); break; }
                if (++rendered == frames && !screenshot.empty()) capture(screenshot);
                if (frames && rendered >= frames) break;
            }
            window_controller = nullptr;
        }
        Rml::RemoveContext("athena");
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        result = 1;
    }
    Rml::Shutdown();
    Backend::Shutdown();
    return result;
}
