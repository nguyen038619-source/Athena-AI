# Dependency inventory

No system-wide software was installed. The build used Apple Clang 21.0.0 on arm64 macOS 26.6.2, with C++20 and CMake 4.4.4. Only macOS was executed and tested.

| Dependency | Version used / acquisition | License / role |
|---|---|---|
| RmlUi | 6.1; hash-checked FetchContent archive | MIT; native UI and official GLFW_GL3 backend |
| nlohmann/json | 3.12.0; hash-checked FetchContent archive | MIT; JSON transport |
| CLI11 | 2.5.0; hash-checked FetchContent archive | BSD-3-Clause; native argument parsing |
| cpp-httplib | 0.20.0; hash-checked FetchContent archive | MIT; HTTP client/server |
| GLFW | 3.5.1; preinstalled Homebrew | zlib/libpng license; window/input/clipboard |
| FreeType | 2.15.0; preinstalled Homebrew | FreeType License option; font engine |
| OpenSSL | 3.6.4; preinstalled Homebrew | Apache-2.0; CSPRNG and HMAC verification |
| SQLite | 3.54.1; preinstalled Homebrew | Public domain; credential metadata |
| OpenGL | 4.1 runtime; macOS framework | OS framework; rendering |
| LatoLatin | RmlUi 6.1 sample font assets | SIL OFL 1.1; bundled regular/bold faces and license |
| Menlo | OS-provided; not redistributed | macOS font; technical text |
| Python | 3.15.2 found by CMake | Test harness only; not a runtime dependency |
| clang-format | 21.1.8; temporary uv tool cache | Developer formatting tool; not a runtime dependency |

Archive SHA-256 values are recorded in CMakeLists.txt and cmake/Communication.cmake. Downloaded archives/sources stay in ignored `.dependencies/` or CMake's build cache. Normal fresh builds fetch the same fixed archives; local source overrides in `.dependencies/` support this sandbox's offline rebuild. Override trees must remain unmodified if reproducing those archive builds. System-library versions above record the tested environment; they are not vendored or a claim of bit-for-bit binary reproducibility. Other installed compatible versions may require separate validation.

Original upstream copyright/license notices remain in fetched sources. Bundled font notices are in ui/fonts/LICENSE.txt. The project's own license remains unselected as stated in the README.
