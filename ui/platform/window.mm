#import <Cocoa/Cocoa.h>
#define GLFW_INCLUDE_NONE
#define GLFW_EXPOSE_NATIVE_COCOA
#include "window.hpp"
#include <GLFW/glfw3.h>
#include <GLFW/glfw3native.h>
#include <utility>
namespace athena {
void merge_title_bar(GLFWwindow *handle, std::function<bool(float, float)> press) {
    NSWindow *window = glfwGetCocoaWindow(handle);
    int width, height;
    glfwGetWindowSize(handle, &width, &height);
    window.styleMask |= NSWindowStyleMaskFullSizeContentView;
    window.titlebarAppearsTransparent = YES;
    window.titleVisibility = NSWindowTitleHidden;
    window.titlebarSeparatorStyle = NSTitlebarSeparatorStyleNone;
    window.appearance = [NSAppearance appearanceNamed:NSAppearanceNameDarkAqua];
    window.toolbar = [[NSToolbar alloc] initWithIdentifier:@"athena"]; // An empty toolbar centers the buttons in a taller strip.
    window.toolbarStyle = NSWindowToolbarStyleUnified;
    glfwSetWindowSize(handle, width, height);
    auto show = [window](NSNotificationName name, BOOL visible) {
        [NSNotificationCenter.defaultCenter addObserverForName:name object:window queue:nil usingBlock:^(NSNotification *) { window.toolbar.visible = visible; }];
    };
    show(NSWindowWillEnterFullScreenNotification, NO);
    show(NSWindowWillExitFullScreenNotification, YES);
    [NSEvent addLocalMonitorForEventsMatchingMask:NSEventMaskLeftMouseDown handler:^NSEvent *(NSEvent *event) {
        if (event.window != window) return event;
        const float x = event.locationInWindow.x, y = window.contentView.frame.size.height - event.locationInWindow.y;
        return y >= 0 && y < 52 && x > 76 && press(x, y) ? nil : event;
    }];
}
} // namespace athena
