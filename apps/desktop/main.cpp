#include "ui/assets.hpp"
#include "ui/controllers/workspace.hpp"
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
static athena::Workspace *workspace = nullptr;
bool shortcuts(Rml::Context *, Rml::Input::KeyIdentifier key, int modifiers, float, bool priority) {
    if (!priority)
        return true;
    if (key == Rml::Input::KI_ESCAPE) {
        Backend::RequestExit();
        return false;
    }
    if ((modifiers & (Rml::Input::KM_CTRL | Rml::Input::KM_META)) && key == Rml::Input::KI_K) {
        workspace->document->GetElementById("search")->Focus();
        return false;
    }
    return true;
}
int main(int argc, char **argv) {
    athena::locate_assets(argv[0]);
    int frames = 0;
    std::string screenshot, page = "overview";
    bool self_test = false;
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "--smoke-frames" && i + 1 < argc)
            frames = std::stoi(argv[++i]);
        else if (arg == "--capture" && i + 1 < argc)
            screenshot = argv[++i];
        else if (arg == "--page" && i + 1 < argc)
            page = argv[++i];
        else if (arg == "--self-test") {
            self_test = true;
            frames = 60;
        }
    }
    if (!Backend::Initialize("ATHENA — Intelligence for Intelligence", 1380, 900, true))
        return 1;
    Rml::SetSystemInterface(Backend::GetSystemInterface());
    Rml::SetRenderInterface(Backend::GetRenderInterface());
    if (!Rml::Initialise()) {
        Backend::Shutdown();
        return 1;
    }
    try {
        if (!Rml::LoadFontFace(athena::asset_directory + "/fonts/LatoLatin-Regular.ttf"))
            throw std::runtime_error("Font loading failed");
        Rml::LoadFontFace(athena::asset_directory + "/fonts/LatoLatin-Bold.ttf");
#ifdef __APPLE__
        Rml::LoadFontFace("/System/Library/Fonts/Menlo.ttc");
#endif
        auto *context = Rml::CreateContext("athena", {1380, 900});
        if (!context)
            throw std::runtime_error("Context creation failed");
        {
            athena::Workspace controller(context);
            workspace = &controller;
            if (self_test)
                controller.self_test();
            controller.navigate(page);
            int rendered = 0;
            while (Backend::ProcessEvents(context, shortcuts)) {
                controller.tick();
                context->Update();
                Backend::BeginFrame();
                context->Render();
                Backend::PresentFrame();
                if (++rendered == 15 && !screenshot.empty())
                    capture(screenshot);
                if (self_test && rendered == 20)
                    glfwSetWindowSize(glfwGetCurrentContext(), 1200, 760);
                if (self_test && rendered == 40)
                    glfwSetWindowSize(glfwGetCurrentContext(), 1380, 900);
                if (frames > 0 && --frames == 0)
                    break;
            }
            if (self_test)
                std::cout << "Native navigation, form and dialog self-tests passed.\n";
            workspace = nullptr;
        }
        Rml::RemoveContext("athena");
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        Rml::Shutdown();
        Backend::Shutdown();
        return 1;
    }
    Rml::Shutdown();
    Backend::Shutdown();
    return 0;
}
