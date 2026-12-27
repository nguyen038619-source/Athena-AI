#pragma once
#include <functional>
struct GLFWwindow;
namespace athena {
// Puts the close, minimize and zoom buttons inside the app instead of on a bar above it. Does nothing outside macOS.
// `press` gets clicks in the top strip, in window points, and says whether something was there. Empty space still drags the window.
void merge_title_bar(GLFWwindow *window, std::function<bool(float x, float y)> press);
} // namespace athena
