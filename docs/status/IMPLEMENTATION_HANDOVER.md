# ATHENA Phase I implementation handover

> The desktop described here has since been replaced by one chat window that uses the local MCP bridge and no API key. See [Native presentation architecture](../integration/RMLUI_ARCHITECTURE.md). The "Implemented presentation" section and the native checks below are a record of the earlier app.

ATHENA now has a native C++20/RmlUi desktop, an independent C++ CLI, a local HTTP gateway, shared request contracts and KeyForge credential lifecycle management. The research algorithms and data engines remain unavailable. No public service was deployed, and no intelligence results or scientific statistics were fabricated.

## Build

Run from the repository root. Existing local prerequisites are CMake, a C++20 compiler, GLFW, FreeType, OpenSSL 3 and SQLite. Dependency versions and archive hashes are documented in [docs/DEPENDENCIES.md](../DEPENDENCIES.md). This implementation was built and executed on arm64 macOS only.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j 8
```

CMake targets are `athena-desktop`, `athena-cli` (output binary `athena`), `athena-gateway` and `athena-infrastructure-tests`. To omit the desktop on a headless build, configure with `-DATHENA_DESKTOP=OFF`. Headless Linux compilation has not been tested. Windows KeyForge deliberately refuses insecure state initialization until a proper ACL adapter exists.

The chosen native renderer is RmlUi's official `GLFW_GL3` backend. GL2 failed on this SDK because its AGL header is no longer present. GL3 started with OpenGL 4.1 and rendered the actual UI. OpenGL is deprecated on macOS, so long-term platform maintenance remains a consideration. No custom graphics engine was written.

## Launch

Open the desktop chat window:

```sh
open build/athena-desktop.app
```

Or launch the binary directly:

```sh
./build/athena-desktop.app/Contents/MacOS/athena-desktop
```

Run the independently executable CLI:

```sh
./build/athena --help
./build/athena --version
./build/athena doctor --json
```

To install `athena` and `athena-gateway` into a chosen prefix and use them from any directory, see [CLI_INSTALLATION.md](../integration/CLI_INSTALLATION.md). A bare `athena` in a terminal opens the conversational training-data workspace; `athena chat` opens it explicitly. Redirected invocation shows help, and JSON/automation commands remain non-interactive. No package-manager package or binary release has been published.

Initialize the local administrator once, with its one-time secret delivered directly into the current shell's environment. This avoids a plaintext bootstrap file. It does not persist the secret or print it to ordinary terminal output. Save the credential into your secure store before ending that shell.

```sh
export ATHENA_API_KEY="$(./build/athena-gateway --state .athena --project local --environment test --bootstrap | python3 -c 'import json,sys; print(json.load(sys.stdin)["secret"])')"
export ATHENA_BASE_URL=http://127.0.0.1:8090
export ATHENA_PROJECT=local
export ATHENA_ENVIRONMENT=test
./build/athena-gateway --state .athena --project local --environment test --port 8090
```

The gateway stays in the foreground. Use a second terminal for clients; it must receive its own credential environment, or use the macOS Keychain login below. Do not rerun bootstrap against an initialized store. Do not print or paste credentials into source files. The initial administrator was not created in the user's repository during verification; tests used disposable temporary state.

From a shell containing a credential:

```sh
printf '%s' "$ATHENA_API_KEY" | ./build/athena auth login --token-stdin
./build/athena auth status --json
./build/athena status --json
./build/athena keys create --name training-pipeline --scope data:evaluate --scope system:read --expires-days 30 --json
./build/athena keys list --json
```

Creation and rotation intentionally return their new secret once. Store it securely; subsequent inspection only returns metadata. `auth logout` removes the Keychain item, while an inherited `ATHENA_API_KEY` still takes precedence. Keychain code compiles against Apple's SecItem API, but interactive login/logout was not tested against the user's store. No plaintext fallback exists.

An external client may send the following from a shell containing an appropriately scoped credential. Its current expected result is HTTP 501 with `RESEARCH_MODULE_NOT_IMPLEMENTED`:

```sh
curl -sS "$ATHENA_BASE_URL/v1/evaluation/jobs" \
  -H "Authorization: Bearer $ATHENA_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"dataset_id":"training_dataset","model_id":"downstream_model","objective":"Improve classification accuracy"}'
```

## Implemented presentation

Persistent navigation includes Overview, Data Discovery, Data Filtering, Data Evaluation, Datasets, Models, Skill Gaps, Intelligence, API Keys, API Playground, Terminal, Architecture, Documentation and Settings. There are native forms, search, breadcrumbs, collapse/width controls, keyboard shortcuts, scrolling panels, connection states, honest research empty states and a geometric wordmark.

Discovery includes model/objective/modality/source/license/budget/output inputs and an unavailable candidate/acquisition surface. Filtering includes constraints and unavailable before/after counts. Evaluation separates integrity, quality, relevance and model-specific utility, with uncomputed confidence/provenance/explanation surfaces. Research cards define conceptual integration inputs/outputs without assuming scientific representations.

Key management calls the actual gateway for generation, masked inventory, immediate revocation and transactional rotation. Secrets have explicit copy/dismiss controls. Destructive operations require typing CONFIRM. The playground sends fixed local requests, displays status/timing/ID/response, and provides cURL, Python, TypeScript and CLI examples. The terminal is a constrained API selector, never a shell.

Conversational terminal sessions send raw natural-language descriptions through `/v1/conversation/messages`. The gateway validates bounded messages/history and data:discover permission, then invokes the replaceable conversation backend. It currently returns an honest unavailable response. This is the presentation and communication layer for the intended terminal experience; no language model, research planner or acquisition engine was implemented. `/setup` provides secure onboarding guidance, and `/new` clears in-memory context.

## Endpoint availability

| Endpoint group | Current behavior |
|---|---|
| GET `/health` | Unauthenticated local liveness |
| GET `/v1/auth/status` | Authenticated identity and scopes |
| GET `/v1/system/status`, `/v1/system/capabilities` | Real local gateway status and explicit unavailable modules; requires system:read |
| POST/GET `/v1/keys` | Administrative creation/masked listing |
| GET/DELETE `/v1/keys/{id}` | Administrative inspection/revocation |
| POST `/v1/keys/{id}/rotate` | Administrative replacement; overlap 0–3600 seconds |
| POST `/v1/conversation/messages` | Authenticated conversational intake; explicit 501 until the engine is connected |
| POST discovery/filtering/evaluation jobs | Authentication, scopes and schema validation, then explicit 501 |
| Jobs, datasets, exports, models and feedback | Authenticated reserved contracts; explicit 501 |

All paths, fields, required scopes and response conventions are in [docs/api/openapi.yaml](../api/openapi.yaml). That file uses JSON syntax, which is valid YAML 1.2. README examples outside the updated implementation-status section remain the earlier product specification; use the handover/OpenAPI for implemented paths.

## Validation

```sh
ctest --test-dir build --output-on-failure
```

Final verification passed all five CTest entries, including 552 infrastructure assertions, CLI help/version checks, 105 real HTTP/CLI checks and conversational pseudo-terminal integration. Conversational terminal integration additionally exercises a real pseudo-terminal, default interactive launch, raw request submission, slash commands, no-color mode, authentication boundaries, validation and clean exit. The native smoke check runs separately.

The tests cover secure random credential uniqueness, verification, invalid secrets, expiration, revocation, issuance scope ceilings, ordinary/admin separation, project and environment isolation, usage/rate limits, atomic rotation and overlap, secret-free inventory/persistence, schema validation, duplicate keys, nesting/body limits, HTTP errors, request identifiers, CLI parsing/JSON/stdin/exit codes, real loopback requests and graceful shutdown.

Native checks exercise every workspace, keyboard text input, pointer navigation, collapse, form values, credential dialogs, window resizing, DPI ratio changes and actual UI HTTP issuance/listing/rotation/revocation. Evaluation from the UI returns the explicit unavailable response. All test credentials are generated in temporary stores and redacted from reports.

Actual framebuffer captures are in [docs/screenshots/](../screenshots). The computer-use tool timed out attaching to the native app, so verification used the app's native render loop, in-app assertions and real front-buffer captures. Multi-monitor transitions, screen-reader accessibility, IME composition, clipboard manager behavior and Windows/Linux visuals remain untested. These are not claimed as verified.

## Security and integration

KeyForge uses OpenSSL CSPRNG secrets of 256 bits, HMAC-SHA256 verifiers, constant-time comparison and SQLite metadata. State is owner-only; unsafe existing permissions and symlinks are refused. Separate administrator authority, project/environment binding, expiration, revocation and scope checks are enforced at the gateway. The service is hard-bound to IPv4 loopback, with four workers, a 16-connection task queue, 64 KiB bodies and bounded socket inactivity timeouts. Minute quotas are single-process. Full security decisions and limits are in [CREDENTIAL_ARCHITECTURE.md](../security/CREDENTIAL_ARCHITECTURE.md).

The server verifier key is an owner-only file, not a hardware-backed vault. Memory/clipboard erasure is best effort. No TLS, remote deployment, distributed quota service, administrative federation, automatic recovery, scientific jobs or production operations are included. Keep this local. The macOS bundle includes UI resources but still depends on installed native dynamic libraries; it is not signed, notarized or packaged for distribution.

Backend integration lives at `communication/backend_bridge/backend.hpp`, with construction in `apps/gateway/main.cpp`. Native UI and CLI share `communication/client/` and `communication/contracts/`. Researchers can replace `UnavailableBackend` without rewriting the access/presentation layers. Before connecting long-running computation, add bounded job scheduling, deadlines/cancellation and context-aware resource ownership, as detailed in [BACKEND_INTEGRATION.md](../integration/BACKEND_INTEGRATION.md).

Research directories remain untouched. No neural layers, quantum operations, model training/inference, gap detection, curiosity, Monte Carlo policies, discovery, extraction, filtering, ranking, quality scoring, deduplication, verification or scientific mathematics were implemented.
