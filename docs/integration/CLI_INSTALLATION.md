# Installing the athena command

ATHENA has a native command-line executable. Install it once, then run `athena` from any terminal directory. Running `athena` displays its commands; use `athena status`, `athena doctor` and the other subcommands for operations. It is currently a command-based developer client, not an interactive conversational terminal agent.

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
athena
athena --version
athena doctor --json
```

The PATH command applies to the current shell. Add it to your shell configuration yourself if you want it in future terminals. Installation writes the executables and this guide under the selected prefix; it does not change shell settings or start services.

If the regular desktop build already exists, use `cmake --install build --prefix "$HOME/.local" --component cli` instead of building again. The `cli` component installs `athena` and `athena-gateway`, excluding third-party development files and desktop resources.

The CLI can launch independently, but authenticated data commands require a running local gateway and an API credential. Use the repository's IMPLEMENTATION_HANDOVER.md for one-time administrator bootstrap and client authentication. Research operations currently return explicit unavailable responses.

## Distribution still to prepare

One-command package-manager installation requires tested platform binaries, native dependency handling, release automation, signing where appropriate, and a package-manager entry. Windows credential storage and state permissions also need platform adapters. Do not advertise `brew install athena`, `npm install -g athena` or another registry command until an actual ATHENA package has been published under a verified name.
