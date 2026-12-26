# Editor adapters

The existing ATHENA native UI is unchanged. These are optional standalone editor
adapters around the same versioned athena-judge CLI. No telemetry is implemented.

## VS Code

Node >=22.18 with node:module.stripTypeScriptTypes builds the TypeScript source
offline, without npm installs. This API is experimental in the tested Node 26
runtime; the build reports Node's warning. The extension has no runtime npm deps.

```sh
node editors/vscode/scripts/build.cjs
node --test editors/vscode/tests/*.cjs
python3 scripts/package_editor.py
```

This creates `dist/athena-codejudge-local-0.1.0.vsix`. Install locally using VS
Code's **Extensions: Install from VSIX** command, or `code --install-extension`
with that path if VS Code's CLI exists. No marketplace publication is performed.
Packaging was checked locally; interactive VS Code loading has not been tested
because VS Code is unavailable on this machine. Licensing must be approved before
distribution; the local extension remains UNLICENSED.

Set codejudge.cliPath to the executable athena-judge path (or its PATH name, never
a shell command/argument string). If using pip --target, the CodeJudge module
must also be importable in the extension's inherited environment, for example
through PYTHONPATH. A normal virtual-environment installation is preferable for
everyday use. Set codejudge.problemPath to a trusted ProblemSpec JSON file for
**CodeJudge: Run Configured Judge**. Its explicit invocation requests execution,
but the current CLI still refuses without an isolated runner.

**Analyze Current File** uses a private temporary snapshot outside the workspace
and cleans it after completion/cancellation. Static edits debounce; no dynamic
judge runs on save. Workspace trust is required, CLI invocation uses argument
arrays without a shell, and at most one CLI process is active. Stale generations
and source hashes are checked, diagnostics clear on edits/close/failure, output
is bounded and timed out, and the report panel treats report data as text with a
nonce-based CSP. Unicode codepoint columns convert to VS Code UTF-16 columns.
C++ trusted-host opt-in is intentionally not automatically set by the editor.

Host/protocol tests cover mapping, Unicode, malformed reports, schema version
mismatch, cancellation generations, untrusted workspace and missing executable.
These are not a substitute for a real VS Code Extension Host integration test.
The Node stripper removes types but does not perform TypeScript type checking.

## Neovim (optional)

Requires Neovim >=0.10 and an importable CLI installation. Copy or symlink the
adapter into the user's chosen Lua runtime path after reviewing it:

```lua
require('codejudge').setup({ cli = '/absolute/path/to/athena-judge' })
vim.keymap.set('n', '<leader>cj', require('codejudge').analyze)
```

The adapter analyzes saved Python/C++ files only, uses argument arrays, validates
the protocol, rejects stale changedtick/generation results and maps diagnostics
to UTF-8 byte columns. It never automatically executes a judge. Neovim lacks the
VS Code workspace-trust model: invoke it only in trusted local projects. Neovim
is not installed here, so interactive Lua integration is unverified. LSP is deferred.
