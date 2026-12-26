# Native presentation architecture

The application uses RmlUi 6.1 with its official `GLFW_GL3` backend. GLFW creates the native window and supplies keyboard, pointer, clipboard, resizing and monitor density events. FreeType renders bundled SIL-OFL LatoLatin fonts. macOS Menlo is loaded from the OS for technical text; the font is not redistributed. There is no browser, JavaScript or Electron runtime.

`apps/desktop/main.cpp` owns backend startup, RmlUi interfaces, fonts, the context, frame loop and shutdown. RmlUi shuts down before the backend. CMake creates a macOS application bundle and copies interface resources into it. Homebrew dynamic libraries remain local build dependencies; this is not a signed distributable package.

`ui/documents/shell.rml` defines the persistent shell. Individual RML fragments define each workspace. `ui/styles/athena.rcss` defines the graphite palette, muted sage accent, geometric mark, typography, spacing, native controls, empty states and information panels. RmlUi does not provide a browser user-agent stylesheet: structural display rules are explicit. Only supported RCSS features are used; parser output and framebuffer captures were checked.

`ui/controllers/workspace.*` handles navigation and presentation actions. Shell titles and connection status use a RmlUi data model. Forms use native RmlUi controls. Search filters workspace navigation; Ctrl/Cmd-K focuses search. Collapse and width controls adjust navigation; workspaces scroll within a persistent shell. Escape requests graceful application shutdown.

Network operations run on a bounded single outstanding asynchronous task, keeping the render loop responsive. The controller applies completed responses on the UI thread. API responses are escaped before presentation. Session history contains only method/path/status/duration/request ID; full authorization headers are never retained there. Key secrets have a dedicated one-time reveal and explicit copy/dismiss actions; leaving the keys workspace clears the reveal. Rotation and revocation require typing CONFIRM.

The terminal is a constrained API command selector. It never launches a shell. The playground selects only fixed ATHENA endpoint paths and the shared client accepts only numeric IPv4 loopback endpoints. Configuration is non-secret JSON; credentials come from the environment or OS store.

## Verification

`--self-test` exercises every workspace, form controls, native keyboard text input, pointer navigation, collapse, credential dialog visibility and DPI ratio changes. The host resizes the window during the render loop. `scripts/native_smoke.py build` additionally uses a temporary gateway and disposable administrator to exercise UI issuance, inventory, rotation, revocation and evaluation's 501 response.

`--page <workspace> --capture <path.ppm> --smoke-frames 30` captures the actual native front buffer after rendering. Saved PNGs in `docs/screenshots/` are converted from those captures. They are not design mockups or browser screenshots. Physical multi-monitor DPI transitions, screen readers, IME composition, clipboard managers and Windows/Linux appearance still need manual platform testing. The computer-use tool timed out attaching to the app; automated in-app checks and actual framebuffer captures were used instead.
