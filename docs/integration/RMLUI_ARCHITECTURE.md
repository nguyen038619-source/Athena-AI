# Native presentation architecture

The desktop app is one chat window: saved chats on the left, the conversation and chat box on the right. It uses RmlUi 6.1 with its official `GLFW_GL3` backend. GLFW creates the native window and supplies input, clipboard, resizing and monitor density events. FreeType renders the bundled SIL-OFL LatoLatin fonts. There is no browser, JavaScript or Electron runtime.

`apps/desktop/main.cpp` owns backend startup, RmlUi interfaces, fonts, the context, frame loop and shutdown. CMake creates a macOS application bundle and copies the interface resources into it. Homebrew dynamic libraries remain local build dependencies; this is not a signed distributable package.

`ui/documents/chat.rml` defines the window and `ui/styles/chat.rcss` its style. `ui/controllers/chat_window.*` handles input and draws messages. RmlUi has no browser user-agent stylesheet, so structural display rules are explicit.

## Connection to ATHENA

`ui/mcp/client.*` starts `python3 -m training_lab mcp` as a child process and exchanges JSON-RPC messages with it over stdin and stdout. One worker thread owns that process, so the window stays responsive. There is no network port, gateway or API key.

| Bridge tool | Use |
|---|---|
| `chat` | Send a message; without a `chat_id` it starts a new chat |
| `list_chats`, `open_chat`, `delete_chat` | Saved chats |
| `confirm_training` | Start the training offered in a chat's latest message |
| `run_status`, `stop_run` | Follow or stop a run |
| `bridge_status`, `recorded_results`, `recorded_tasks` | Connection state and the recorded run behind the home screen panels |

Fixed rules in `training_lab/chat.py` handle ATHENA's own actions. A plain request that one agent tool fully answers runs that tool, with no model. Other questions go to the local teacher model, if its file is connected. Pasted code is read, never run.

Confirmed training uses `teach --train --improve`. `run_status` lists its `rounds` with check scores; `kept` is null while a round is undecided.

A chat message alone never starts training. ATHENA answers a training request with a confirm card, and `confirm_training` accepts it once, only while it is the latest message and only if the bridge was started with `--allow-training`. The app passes that flag when both model files are connected. Closing the bridge stops its active run.

### Agent tools

`training_lab/chat_tools.py` holds nine tools: weak spots, round comparison, one task's answers, testing an expression, practice exercises, a device check, run history, and reading and saving notes. The bridge also lists them for other MCP clients. None can train, delete or run commands. Notes are one JSON file beside the chats folder.

`training_lab/tool_use.py` lets the teacher call them in the format of the official Qwen2.5-Coder chat template: `<tools>`, `<tool_call>` and `<tool_response>` blocks. It also accepts missing tags and fenced JSON. Each call is checked against the tool's schema, and one bad reply per question can be repaired. An answer gets at most five calls, identical calls are refused, and old history is dropped first to fit the 4,096-token window. Tool results are sent as data with their tags escaped. `propose_training` only shows the confirm card, and `save_note` is offered only when the user's message mentions notes or remembering. Replies made with tools carry `steps`, which are saved with the chat.

No weights were trained for this. It has been tested with stand-in processes, not the real teacher. `python3 -m training_lab tool-eval --teacher FILE` scores the teacher's first move on the questions in `training_lab/tool_use_eval.json`. It runs no tool and trains nothing.

`training_lab/sessions.py` saves each chat as one JSON file in the Git-ignored `.athena/chats` folder. `--chats FOLDER` selects another folder. Files are replaced whole, and an unreadable file is left out of the list.

## Verification

`training_lab/tests/test_chat.py` and `training_lab/tests/test_mcp_bridge.py` cover the bridge with stand-in processes. They load no model. The CTest entry `desktop-mcp-client` covers the C++ client. `python3 tests/desktop_test.py build` clicks and types through the real app with disposable chats and a stand-in for training. `scripts/build_icons.py` draws the icons in `ui/images`. Chat and training with the real models, screen readers, IME composition and Windows or Linux appearance have not been tested.
