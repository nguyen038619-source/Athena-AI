# Installing the athena command

ATHENA has a native command-line executable. Install it once, then run `athena` from any terminal directory. Running `athena` in a terminal opens a conversational training-data workspace. Describe what data your AI needs in your own words. Use `/status`, `/setup`, `/new`, `/help` and `/exit` inside the session. `athena chat` also opens it explicitly. Automation commands such as `athena status --json` remain available; redirected input and JSON mode never enter an interactive session.

Publishing source to GitHub does not register a command on people's devices. First-time users need a download/install step. A future signed binary release or package-manager distribution can simplify this; neither has been published yet.

## Current source installation

The following assumes Git, CMake, a C++20 compiler, OpenSSL 3 and SQLite development libraries are already available. Only macOS arm64 has been tested. This headless configuration does not require RmlUi, GLFW or FreeType.

```sh
git clone https://github.com/nguyen038619-source/Athena-AI.git
cd Athena-AI
cmake -S . -B build-cli -DCMAKE_BUILD_TYPE=Release -DATHENA_DESKTOP=OFF
cmake --build build-cli --target athena-cli athena-gateway -j 8
cmake --install build-cli --prefix "$HOME/.local" --component cli
export PATH="$HOME/.local/bin:$PATH"
athena --version
athena doctor --json
athena
```

The PATH command applies to the current shell. Add it to your shell configuration yourself if you want it in future terminals. Installation writes the executables and this guide under the selected prefix; it does not change shell settings or start services.

If the regular desktop build already exists, use `cmake --install build --prefix "$HOME/.local" --component cli` instead of building again. The `cli` component installs `athena` and `athena-gateway`, excluding third-party development files and desktop resources.

The CLI can launch independently, but authenticated data commands require a running local gateway and an API credential. Use the repository's docs/status/IMPLEMENTATION_HANDOVER.md for one-time administrator bootstrap and client authentication. Conversational requests use the same authenticated gateway, through `/v1/conversation/messages`, and require data:discover. The conversational engine and data engines are not connected: the session reports this honestly. It does not currently understand intent, search for data or download records. Conversation context is kept only in the client process, with at most six turns sent per request; `/new` clears it. No external model provider or paid service has been configured.

## Distribution still to prepare

One-command package-manager installation requires tested platform binaries, native dependency handling, release automation, signing where appropriate, and a package-manager entry. Windows credential storage and state permissions also need platform adapters. Do not advertise `brew install athena`, `npm install -g athena` or another registry command until an actual ATHENA package has been published under a verified name.
