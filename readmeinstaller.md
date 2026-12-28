# Install ATHENA

New here? Read the [introduction](README.md) first.

| Part | What you need | Download |
|---|---|---|
| [1. Desktop app](#1-open-the-desktop-app) | Apple silicon Mac | Small |
| [2. Terminal](#2-use-the-terminal) | Python 3.12 or newer, any system | None |
| [3. Teacher model](#3-download-the-teacher-model) | About 8 GB of free memory | 4.7 GB |
| [4. AI agent](#4-connect-an-ai-agent-through-mcp) | An agent that supports MCP | None |

Parts 1 and 2 work without any model. The terminal shows the recorded results. The app also finds weak spots, tests answers and checks Python code.

ATHENA runs on your device. **The model being trained is a local file, so it needs no API key.**

## 1. Open the desktop app

Tested on an Apple silicon Mac with [Homebrew](https://brew.sh):

```sh
git clone https://github.com/nguyen038619-source/Athena-AI.git
cd Athena-AI
brew install cmake glfw freetype openssl@3 sqlite
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j 4
open build/athena-desktop.app
```

The app is one chat window: your chats on the left, the chat box on the right. It needs Python 3.12 or newer and talks to
ATHENA through the local MCP bridge, with no API key. Try "Show my results", or paste some Python to have it checked.
Open questions need the teacher and packages from step 3. Planning and training also need a student model.
Training starts only after you confirm it. It runs in up to four rounds, tests the student on 48 check exercises after each one, and
keeps a round only if more are solved and no skill gets worse. A last set of 24 unseen exercises can still send it back to the
original model. This loop is tested only with a simulated student. Whether it improves the real one is unproven until it runs on
the owner's PC. Chats are saved on your device in `.athena/chats`. The home screen has six animated
panels, all drawn from the recorded run: overview, data flow, training replay, test board, skills and answers.

These requests use the agent's tools and need no model: "What is it bad at?", "Compare the rounds", "Can my computer run this?",
"Test max(p)-min(p) on prediction range", "Remember that ..." and "Show my notes". For open questions, the local teacher can call
the same tools, up to five per answer. It can offer a training run but never start one. This relies on the tool calling already
built into the teacher's Qwen2.5 base model, plus good prompting: no weights were trained for it. It has been tested only with
stand-ins and has no score yet. To score the real teacher on 41 saved questions, run this on the PC that has the model:

```bash
.venv/bin/python -m training_lab tool-eval --teacher qwen2.5-coder-7b-instruct-q4_k_m.gguf
```

## 2. Use the terminal

This needs only Python 3.12 or newer, on any system. Get the code, then show the recorded results:

```sh
git clone https://github.com/nguyen038619-source/Athena-AI.git
cd Athena-AI
python3 -m training_lab results
```

If you already have the code from step 1, run only the last line.

On Windows, type `python` instead of `python3`.

## 3. Download the teacher model

The teacher is the model that trains other models. It has two parts:

- ATHENA's trained planning weights, which are already in this repository ([`policy_v2.npz`](teacher_model/harness/policy_v2.npz)).
- The 7B base they run on, Qwen2.5-Coder-7B-Instruct (4.7 GB, Apache 2.0). GitHub doesn't accept files that large, so one command
  fetches it from its publisher, checks it and carries on if the connection drops:

```sh
python3 -m training_lab get-teacher
```

You can also use the [direct link](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/13fb94bfda8c8cf22497dc57b78f391a9acb426a/qwen2.5-coder-7b-instruct-q4_k_m.gguf)
and save the file in the `Athena-AI` folder. Then install the packages that run it. On a Mac or Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r teacher_model/requirements.txt --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
```

On Windows:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r teacher_model/requirements.txt --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
```

Reopen the desktop app. It finds the teacher and the packages by itself, and you can ask open questions. Those answers come from the 7B
base; ATHENA's trained weights are added when it plans a lesson. Allow about 8 GB of free memory.

Planning and training also need the small student model that gets trained. It isn't part of this download. To run that experiment, see
the [training guide](teacher_model/harness/README.md). It can teach four skills so far: gradients, prediction errors, classification and statistics.

## 4. Connect an AI agent through MCP

The bridge lets an agent such as Claude Code or Codex work with ATHENA:

```text
AI agent  <-- MCP over stdin/stdout -->  ATHENA bridge  <-->  teacher and student models on your device
```

Add this to your agent's MCP settings, with your own full paths:

```json
{
  "mcpServers": {
    "athena": {
      "command": "/full/path/Athena-AI/.venv/bin/python",
      "args": ["-m", "training_lab", "mcp",
               "--teacher", "/full/path/Athena-AI/qwen2.5-coder-7b-instruct-q4_k_m.gguf"],
      "env": {"PYTHONPATH": "/full/path/Athena-AI"}
    }
  }
}
```

The agent can chat, read results, check code, plan a lesson and follow a run. It can also list, open and delete saved chats, find weak spots,
compare rounds, test an answer on a task's 4,096 checks, preview practice exercises, check this computer and keep notes in `.athena/notes.json`. It can train only if you add `--allow-training`
to `args`. The bridge opens no network port, and a run stops if the agent disconnects. Leave out the teacher path to
try it without downloading anything. Planning and training also need `--student` with the student model's path. The agent you connect may use its own online account; ATHENA and the student do not.

*Tested:* the bridge's connection, tools and safety checks. *Not yet tested:* a full training run started through the bridge.

## If something goes wrong

| What you see | What to do |
|---|---|
| "ATHENA couldn't start" in the app | Install Python 3.12 or newer, then click "Reconnect" at the bottom left |
| "Connect your models" in the app | Finish step 3, then reopen the app |
| The teacher download stops | Run `get-teacher` again. It carries on from where it stopped |
| "The model packages aren't installed" | Run the two install commands in step 3 from the `Athena-AI` folder |
| "externally-managed-environment" from `pip` | Use the `.venv` commands in step 3 instead of plain `pip` |
| Teaching asks for a student file | That's expected. The student isn't part of the teacher download |
