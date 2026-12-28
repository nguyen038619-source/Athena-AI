# ATHENA

### The AI engineer that trains other AIs.

**It finds what a coding model can't do, teaches it on your own hardware, then tests whether it actually learned.**

ATHENA is a local-first, experimental AI training system for coding models. It investigates whether a specialized AI engineering agent can identify another model's weaknesses, research alternative implementations, design training interventions, and improve the model through verified experiments.

**Engineering intelligence that engineers intelligence.**

> **ForgeHacks project status:** This README describes the current architecture and demonstration protocol. Implementation and experiments are ongoing. Planned capabilities are not claims of completed functionality, measured model improvements, formal verification, or quantum computational advantage. The repository's actual implementation and test results should determine the final feature and experiment status.

## Run it

ATHENA runs on your device. **The model being trained is a local file, so it needs no API key.**

**1. Open the desktop app.** Tested on an Apple silicon Mac with [Homebrew](https://brew.sh):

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

**2. Or use the terminal.** This needs only Python 3.12 or newer, on any system:

```sh
python3 -m training_lab results
```

On Windows, type `python` instead of `python3`.

**3. Download the teacher model.** The teacher is the model that trains other models. It has two parts:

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

**4. Or connect an AI agent through MCP.** The bridge lets an agent such as Claude Code or Codex work with ATHENA:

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

## Recorded result

**See it:** download the repository and open [`demo/index.html`](demo/index.html) in a browser. It replays this run step by step, offline.

ATHENA's 7B teacher was asked to practice whatever its 0.5B coding student scored lowest on. It chose the training plan,
read the development results, then chose a second round. Both models are pretrained Qwen2.5-Coder.

| Student | Test tasks solved |
|---|---:|
| Before training | 0/12 |
| After round one | 2/12 |
| **After round two, directed by ATHENA** | **4/12** |
| Same training budget without ATHENA's second-round focus | 3/12 |

**What this does and does not show.** The student learned. One task of difference does not show that ATHENA's choices
beat plain training: in an earlier three-seed comparison, guided training solved 6, 4 and 2 tasks against 3, 3 and 5.
This is a single small trial, and its 12 test tasks had been used in earlier experiments. Answers are short Python
expressions, and the starting score of 0 includes answers in the wrong format. Gradient tasks rose from 0/4 to 2/4,
while classification fell from 2/2 after round one to 0/2. No checkpoint was promoted.

Evidence: [saved run](teacher_model/harness/adaptive_run/report.json), [method and limits](teacher_model/harness/ADAPTIVE.md)
and [repeat runs](teacher_model/harness/results/replications.json).

## Implementation status (inspected repository)

Inspected and reconciled on 2026-12-27. The architecture below is the target design. **Partial** means code exists but
its complete runtime path or model-specific behavior is not verified.

| Subsystem | Status | Inspected evidence / remaining gap |
|---|---|---|
| Terminal commands and local MCP bridge | Implemented | `training_lab ask`, `results` and `mcp`; no API key. Training through the bridge is not yet run with real models |
| Native desktop app | Implemented | One chat window over the local MCP bridge, with no API key. Chat and training through the app have not been tested with the real models |
| C++ CLI, gateway and KeyForge | Implemented | Native integration suites pass. The gateway serves the `athena` CLI and has its own access key |
| Student registry, immutable bases, approvals, events and Training Lab controls | Implemented | `training_lab/`; immutable promoted-adapter lineage and new approved student interventions supported |
| ATHENA controller inference / structured proposals | Partial | Separate local-model adapter; no owner-provisioned controller run verified |
| Real pretrained-student LoRA training | Partial | Reviewed optional PEFT runtime; only labeled CPU character-fixture updates/reload measured here |
| CodeJudge static analysis | Implemented | Existing analysis/report suite; bounded/unknown claims remain explicit |
| Independent dynamic judge | Partial | Fail-closed Python Docker adapter with correctness-gated wall-time benchmarking; no compatible local daemon/image exercised here |
| Impression, Skill Gap and knowledge ledger | Implemented | Standalone statistical policies, immutable replay, synthetic experiments |
| Automatic development feedback into both knowledge engines | Implemented | Lab-owned ledger precommits forecasts, ingests verified report contracts, preserves replay and separates model/checkpoint scopes |
| Hardware Memory Palace | Partial | macOS native inventory verified; Linux/Windows inventory and target-PC GPU suitability unverified |
| Branch A source research / Branch B independent engineering | Partial | Typed independent-first scheduling, approved local sources and evidence-gated selection tested. A read-only GitHub reader fetches exact approved files at a pinned commit but has not been run live, does not discover repositories by itself, and is not yet fed into Branch A automatically |
| Pre-training readiness, dataset factory and dry run | Implemented | `training_lab dry-run` reaches owner approval with no optimizer step; 74 controller records (24 in the live planning format), 8 development, 13 sealed and 6 held-out planning tasks. Student rows stay ineligible until an isolated judge accepts them |
| Separate controller fine tuning and evaluated promotion | Partial | Prepare, approve, train, evaluate and promote tested on a character fixture; a promoted adapter is used by later proposals. No real controller has been tuned |
| Sealed final-test service | Partial | One-shot, hash-pinned, excluded from feedback; not yet run through a real isolated judge |
| Matched fixed-training control | Partial | Matched configuration prepared and checked; not run |
| One-command PC training session | Partial | `training_lab pc-train` runs controller tuning, both student runs, sealed tests and a results page; tested on fixtures only, not on a real GPU |
| Data-scientist skills for the controller | Partial | Baseline analysis with uncertainty, a five-rule planning guide, practice plans in the live format and an `analyze_experiment` agent tool; tested without a real controller |
| Compiler network | Partial | A small network trained from scratch reads the student's hidden state and the compile tool's report, then decides on one repair. Trained and run end to end on fixtures; not yet with a real student |
| Retention benchmark, QLoRA | Planned | LoRA is the implemented adapter method |
| RattleCP, NNM and Monte Carlo policy exploration | Planned | Optional future research, not a verified demo dependency |
| Improved coding-model checkpoint and before/after benchmark | Partial | Small standalone experiment recorded: 0/12 to 4/12 tasks ([results](#recorded-result)). No checkpoint promoted; no run through the supervised GPU pipeline yet |

See [architecture reconciliation](docs/architecture/RECONCILIATION.md) for the delta
map, solo fixes, actual verification and isolated branch ownership. Existing
foundations and new work are identified there. The ordered steps for a real run
are in [the target-PC handoff](docs/AFTERNOON_HANDOFF.md); no inference that an AI coding
assistant was ATHENA's runtime controller is intended.

## Repository map

Most relevant first:

| Folder | What it holds |
|---|---|
| [`teacher_model/`](teacher_model/README.md) | The teacher: planning policy, training harness, checkpoints and recorded student results |
| [`demo/`](demo/index.html) | Offline replay of the recorded training run |
| `training_lab/` | Terminal commands, the MCP bridge and supervised experiments |
| [`CodeJudge/`](CodeJudge/README.md) | Checks generated code for correctness, then efficiency |
| [`backend/knowledge_base/`](backend/knowledge_base/README.md) | Skill Gap and Impression engines |
| [`hardware_palace/`](hardware_palace/README.md) | Inspects the machine so training fits it |
| `apps/`, `ui/` | The native desktop app and command-line programs |
| `gateway/`, `communication/`, `keyforge/` | Local API server for live runs, and its access keys |
| `scripts/`, `tests/`, `cmake/` | Report builders, integration tests and build support |
| `docs/` | [Guides](docs/guides), [status](docs/status), [architecture](docs/architecture), [research](docs/research) and offline result pages |

## Why ATHENA?

Modern coding models can write programs, debug software and analyze algorithms, but improving the models themselves still requires significant engineering work. Engineers must diagnose weaknesses, select relevant training data, configure optimization routines, evaluate checkpoints and investigate regressions.

ATHENA started as a system for discovering useful training data. That raised a more interesting question: how can an AI determine which information is worth learning in the first place?

Instead of trying to compete with frontier laboratories through computational scale, we decided to investigate smarter training decisions on consumer hardware.

**Research question:** Can AI-directed capability diagnosis, comparative code research and adaptive training improve a coding model more efficiently than conventional fine-tuning under a comparable computational budget?

Our initial target users are independent AI developers, students and researchers working with locally trainable models.

## What makes ATHENA different?

ATHENA is not simply an interface for an existing coding model. Its design combines a specialized AI engineering controller with an independent verification system and a training runtime.

- **Two research branches:** Search existing implementations and independently develop alternatives, then compare them using evidence.
- **Two learning loops:** Improve a separate student model; learn from intervention outcomes to improve the ATHENA controller.
- **Skill Gap Technology:** Diagnose what a model needs to learn.
- **Impression Technology:** Preserve observations and discrepancies between expected and observed outcomes.
- **CodeJudge:** Verify functionality before evaluating computational efficiency.
- **Hardware Memory Palace:** Incorporate actual resource limits into training and optimization decisions.
- **Training Lab:** Run controlled experiments against independent evaluation protocols.

This is an experimental combination of established techniques including code analysis, curriculum learning, teacher–student training, parameter-efficient fine-tuning, and evidence-based experimentation. The effectiveness and novelty of the combined approach must be assessed empirically.

## System architecture

```mermaid
flowchart TD
    U["User / target model"] --> UI["RmlUi desktop / CLI"]
    UI <--> API["API gateway"]
    API <--> C["ATHENA: AI engineering controller"]
    C <--> KB["Knowledge base"]
    C --> D["Target model and architecture diagnostics"]
    D --> SG["Skill Gap Technology"]
    D --> I["Impression Technology"]
    SG --> C
    I --> KB
    C --> P["Research plan and capability targets"]
    H["Hardware Memory Palace"] --> P
    P --> A["Branch A: GitHub research"]
    P --> B["Branch B: independent engineering"]
    A --> A2["Eligible code + analysis + refined candidate"]
    B --> B2["Independent candidate / training intervention"]
    A2 --> J["CodeJudge: correctness first"]
    B2 --> J
    J --> CMP["Comparable efficiency reports"]
    CMP --> S["Approved experiment plan"]
    S --> L["Training Lab / isolated execution"]
    M["Immutable student base checkpoint"] --> L
    L --> K["Candidate artifact or adapter"]
    K --> E["Independent student evaluation"]
    E --> SG
    E --> I
    E --> G["Protected checkpoint review"]
    G --> V["Approved student version"]
    KB --> C
    KB --> F["Eligible verified controller training experiences"]
    F --> T["Separate supervised controller fine-tuning"]
    T --> C2["Evaluated controller candidate"]
    C2 --> Q["Human-approved controller version"]
    Q --> C
```

### The two model roles

| Role | Responsibility |
|---|---|
| **ATHENA controller (teacher)** | An open-weight coding model specialized toward AI engineering. Interprets user objectives, analyzes student architecture and evidence, researches implementations, proposes experiments and interprets results. |
| **Student model** | A separately registered, locally trainable coding model. Receives controlled fine-tuning or other approved interventions. Its original checkpoint remains unchanged. |

The controller's software tools, external knowledge, trainable weights, and underlying inference implementation are distinct. Reading code or storing a new observation does not modify neural parameters. Any controller weight update requires an explicit, separate training operation.

## How the training process works

### 1. Register and inspect the student

The user selects a target model and defines the desired programming capabilities, constraints and training objective through the desktop application or CLI.

The backend inspects accessible metadata: checkpoint identity, model architecture, tokenizer, supported training configuration, module structure, and hardware requirements. It establishes a baseline on development tasks using a fixed evaluation protocol.

ATHENA does not infer a precise internal cause of failure from a single incorrect answer. Observed performance issues and proposed explanations are recorded separately.

### 2. Diagnose skill gaps and record impressions

Skill Gap Technology uses verified observations to identify underperforming or uncertain capabilities, such as graph algorithms, dynamic programming, numerical reasoning, debugging, memory efficiency or boundary conditions.

Impression Technology records the relevant code patterns, observations, expectations and outcomes in the knowledge base. The controller can retrieve this information when choosing a research question or training intervention.

Together they establish an evidence-backed research plan before either research branch begins.

### 3. Explore two complementary approaches

**Branch A — External research.** The GitHub crawler discovers appropriately licensed implementations relevant to the targeted capability, model component, training algorithm or engineering problem. ATHENA examines these implementations and, when appropriate, develops a refined candidate that fits the local system.

**Branch B — Independent engineering.** Given the same requirements and resource constraints, ATHENA independently proposes a candidate implementation, training configuration or fine-tuning strategy.

The branches are logically parallel. On a constrained machine they may be scheduled sequentially; GPU-heavy jobs need not run simultaneously. Both branches retain the original inputs, provenance, assumptions and proposed changes.

Candidate types are kept distinct:

| Intervention type | What changes | How it is evaluated |
|---|---|---|
| Software optimization | Training, inference or supporting code | Functional tests, benchmark conditions, runtime and memory |
| Training strategy | Dataset composition, learning rate, adapter or curriculum settings | Controlled student training and identical held-out assessment |
| Model parameter update | Trainable weights or adapter tensors | Checkpoint reload, parameter-change verification, behavioral evaluation |
| Architecture experiment | Supported model structure or implementation | Compatibility, correctness, resource use and controlled model tests |

Architecture editing is an optional research extension, not required for the first demo. Unsupported model transformations must be rejected rather than silently approximated.

### 4. Compare candidate implementations

CodeJudge applies a correctness-first approach inspired by competitive programming judges.

1. Validate specifications and compatibility.
2. Run compilation and correctness tests where applicable.
3. Reject or defer candidates with failures or insufficient evidence.
4. Evaluate supported complexity bounds and measure runtime and memory under comparable conditions.
5. Produce structured reports that identify trade-offs, evidence and unresolved properties.

CodeJudge does not assume that a finite test suite proves universal correctness, that empirical scaling proves asymptotic complexity, or that an efficient training routine necessarily produces a smarter model.

When one branch proposes a training strategy rather than a directly comparable code implementation, the relevant comparison is a controlled training experiment, not a forced code-score contest.

### 5. Execute and evaluate the training intervention

The Training Lab validates the selected intervention, its dataset snapshot, hardware constraints and approved budget. A trusted training runtime performs the experiment against an isolated copy of the original model.

Our initial approach targets parameter-efficient fine-tuning using LoRA or QLoRA, where supported, rather than full-model training from scratch.

For a frozen pretrained weight matrix $W_0$, a low-rank update has the form:

$$
W' = W_0 + \frac{\alpha}{r}BA
$$

This allows the training runtime to optimize a smaller set of adapter parameters. The actual trainable parameter count, configuration, loss, elapsed time, token budget and checkpoint identity are recorded.

The resulting candidate is independently evaluated on previously unseen programming problems. Development-validation feedback is used for iterative improvement; final protected evaluation is separated from these loops.

### 6. Learn from the outcome and iterate

Every completed intervention produces a record containing its objective, candidate or checkpoint, evidence, resource consumption, assumptions, and measured outcome.

- **Student learning loop:** Approved experiments update a candidate student checkpoint. The next iteration uses the latest approved student version.
- **Controller learning loop:** Skill Gap and Impression update the evidence store and inform ATHENA's subsequent decisions. Verified, training-eligible experiences may also be used in a separate controller fine-tuning experiment. A controller candidate is evaluated before promotion, which the owner approves directly or, for `pc-train`, in advance by typing `TRAIN`.

Neither loop guarantees improvement. Failed interventions and regressions are retained as useful experimental evidence.

## Core engineering subsystems

| Component | Purpose |
|---|---|
| ATHENA inference engine | Model loading, reasoning, tool-mediated research and structured intervention proposals |
| RmlUi desktop, CLI, API gateway | User interaction, task submission, experiment monitoring and control |
| Skill Gap | Versioned capability profiles, uncertainty, diagnosis and prioritization |
| Impression | Immutable experience records, expectation-versus-outcome feedback and evidence-based updates |
| Knowledge base | Provenance, historical experiments, verified code and eligible training examples |
| GitHub crawler | Scoped source acquisition and analysis, licensing and dataset provenance |
| CodeJudge | Static analysis, runtime correctness, supported complexity assessment and performance benchmarking |
| Hardware Memory Palace | Hardware resource graph, telemetry and budget constraints |
| Training Lab | Model registration, controlled training, checkpointing, independent evaluation and reports |
| RattleCP | Optional experimental integration for formal contracts and supported verification properties |
| KeyForge | Implemented local developer credential and API-access management using established security primitives |

The controller is not the sole judge of its own output. Evaluation, training execution, authorization and checkpoint promotion remain separate responsibilities.

## Preliminary mathematical formulation

These are transparent reference formulations for the research architecture, not claims about finalized proprietary learning laws or implemented experimental policies.

### Capability representation

Let $c_i$ denote an independently measured capability of a model. For a binary success metric, a point estimate is:

$$
\hat{p}_i = \frac{s_i}{n_i}
$$

where $s_i$ is the number of verified successful attempts and $n_i$ is the number of comparable verified attempts.

Given a defined target $\tau_i$, the point gap is:

$$
g_i = \max(0, \tau_i - \hat{p}_i)
$$

Sample size, uncertainty and task difficulty matter: a weakly sampled capability is not necessarily deficient, and missing evidence is not a failure. A gap provides a research target, not proof of its cause.

### Impression and experimental feedback

For intervention $a_t$ applied to checkpoint $M_{\theta_t}$, let

$$
M_{\theta_{t+1}} = T(M_{\theta_t}, a_t)
$$

and define its observed capability change as:

$$
\Delta c_{i,t} = c_i(\theta_{t+1}) - c_i(\theta_t).
$$

With an expectation recorded before observing the result,

$$
\delta_{i,t} = \Delta c_{i,t} - \widehat{\Delta c}_{i,t}.
$$

The prediction discrepancy is one source of evidence about the controller's expectations. It does not automatically justify a large neural update: reliability, comparable conditions, metric direction, uncertainty, and possible confounding must be considered.

### Training intervention selection

A candidate constrained objective is:

$$
\max_{a \in \mathcal{A}_{\mathrm{allowed}}}
\; \mathbb{E}[\mathbf{w}^{\top}\Delta\mathbf{c}(a)]
- \lambda C(a) - \mu R(a).
$$

Here $C$ represents normalized computational expenditure, $R$ represents normalized regressions, and $\mathbf{w}$ expresses declared capability priorities. Feasibility constraints include available VRAM, elapsed time, data access, and the approved training budget.

This is a research objective, not proof that a particular optimizer is the best policy. Scores must preserve units, sample counts and uncertainty before combining normalized metrics.

## Hardware-aware training

The target demonstration machine is a consumer desktop:

| Hardware | Target configuration |
|---|---|
| CPU | AMD Ryzen 9 7900X |
| System RAM | 32 GB |
| GPU | NVIDIA GeForce RTX 3060 Ti |
| Dedicated VRAM | 8 GB |

The Hardware Memory Palace represents CPU and logical-core relationships, cache hierarchies, memory pools, GPU resources and relevant execution limits as a typed graph. Measurements and unavailable values are distinguished.

The trainer checks actual available memory, backend compatibility, storage and workload limits. Small open-weight models are the intended initial targets. Qwen2.5-Coder-0.5B-Instruct and Qwen2.5-Coder-1.5B-Instruct are candidate starting checkpoints, subject to authorization, license and actual compatibility. The model used in the final experiment must be recorded from the run manifest.

## Experimental evaluation

A meaningful comparison requires distinguishing improvements to the software stack from improvements to the neural network.

| Group | Purpose |
|---|---|
| Original student | Establish unchanged baseline behavior |
| Fixed fine-tuning control | Establish a conventional training comparison |
| ATHENA-directed candidate | Evaluate the effect of adaptive intervention decisions |
| Unadapted controller (optional) | Measure whether specialist controller fine-tuning adds value |

The student groups start with identical original weights and equivalent evaluation conditions. Where applicable, training data access, token counts, computational budgets, and adapter configurations must be matched or differences disclosed.

We record pass@1 or correctness rate with sample denominators, per-skill success, supported complexity evidence, runtime, memory, training time, token count and retention. Model-only evaluation and tool-assisted performance are reported separately. No improvement is assumed.

The first demonstration focuses on the smallest reproducible end-to-end experiment rather than a claim of general superiority.

### Demonstration checklist

- Register a fresh student model and preserve its original checkpoint.
- Show capability diagnosis and a selected intervention.
- Compare independent and externally researched implementations where available.
- Show actual training telemetry and a saved candidate adapter.
- Evaluate original and candidate checkpoints on the same independent tasks.
- Export the configuration, evidence, measured results, and limitations.

If a mechanism or experiment is unavailable, it should be explicitly marked as pending. Synthetic fixtures must not be presented as measured runs. A fixed-plan baseline must not be called ATHENA-directed training.

**Benchmark results:** See the [recorded result](#recorded-result) and its limits.

## Technology stack and interfaces

People use the native desktop app, built with C++, RmlUi and CMake, or the terminal. AI agents connect through a local MCP bridge. Python handles model training, orchestration and analysis. The AI training stack targets PyTorch, Hugging Face Transformers and PEFT with compatible CUDA/QLoRA support. Code analysis targets native compiler tooling and independent test execution. The GitHub API supplies authorized source discovery.

Exact dependencies, model revisions, supported toolchains and working commands must be drawn from the implemented repository and its dependency manifests. Rattle, optional hardware backends and alternative trainers are not required for the core demonstration.

### Getting started

Follow [Run it](#run-it). The commands below are for developers.

## Tested local commands and smallest honest demo

The verified development environment is macOS arm64, Python 3.15.2, C++20 and
CMake with the repository's cached native dependencies. No pretrained checkpoint
revision is registered by this reconciliation. No model or GPU package is
silently downloaded. Optional package ranges are in
`training_lab/requirements-ml.txt`; they are not a tested PC/GPU lock.

```sh
cmake --build build -j 4
python3 scripts/check_all.py --desktop
python3 -m training_lab --help
```

For a new owned synthetic fixture workspace (choose an unused path):

```sh
python3 -m training_lab init-fixture --workspace /private/tmp/athena-owned-demo
python3 -m training_lab fixture-smoke --workspace /private/tmp/athena-owned-demo
```

These commands perform a real tiny CPU adapter update and reload, explicitly
**not** a pretrained coding-model benchmark or isolated dynamic evaluation.
Owned ASCII coding examples and the character fixture are generated by the
fixture initializer. The optional `research-run.json` also contains two reviewed
operator-provided proposal fixtures and an owned source snapshot; no model
independence or live GitHub crawl is claimed. The base has no third-party pretrained revision; provenance
is `athena-owned-fixture-v1`, with operator-owned example licensing. Outputs are
`smoke/adapter/`, `smoke/checkpoint_manifest.json`, `smoke/last_good.json` and
`smoke/result.json`. To inspect the optional research/scaffold flow, register the
base through the authenticated gateway and create a run from `research-run.json`;
`athena lab research RUN_ID` and `athena lab feedback RUN_ID` expose actual records.
Training-policy candidates remain uncertain until matched experiments exist.
A historical labeled fixture measurement is stored at
`training_lab/experiments/fixture-smoke-v1.json`, bound to its recorded source
hashes; it is not a fresh run of every later code revision.

For the authenticated scaffold/native UI and approved local-model path, follow
[docs/guides/DEMO_RUNBOOK.md](docs/guides/DEMO_RUNBOOK.md) and
[docs/guides/TRAINING_LAB_PC_SETUP.md](docs/guides/TRAINING_LAB_PC_SETUP.md). A real model run additionally
requires approved safetensors weights/tokenizer and license, verified eligible
data, compatible ML dependencies and a successfully probed independent runner.
The active cloud setup is handled by another chat; this audit does not start
paid compute, download models or claim a GPU is present.

## Responsible operation and limitations

- Generated code is untrusted. Dynamic execution requires verified isolation, resource limits and restricted network/filesystem access.
- The model controller proposes structured interventions; it does not have unrestricted host access or authority to modify protected tests, training controls, or its own permissions.
- Original checkpoints are immutable. Candidate versions are evaluated and promoted explicitly.
- Only licensed, training-eligible material with traceable provenance enters training datasets.
- Training and protected test data are separated. Benchmark contamination and duplicate problem families are investigated.
- Runtime measurements are empirical; complexity and formal correctness claims are limited to the evidence actually available.
- A small experiment cannot establish generalization, autonomous scientific discovery, or superiority to frontier models.

## Future research

The near-term goal is to complete reproducible comparisons against conventional fine-tuning and quantify the contribution of each implemented subsystem.

Further directions include Monte Carlo exploration of alternative training strategies, uncertainty-aware curriculum optimization, intervention policy learning across student models, and optional quantum-inspired neural representations.

We want to investigate whether a quantum-inspired inference architecture can explore unconventional training strategies effectively under a matched computational budget. This is a hypothesis, not an assertion that a quantum neural network inherently evaluates more possibilities or achieves quantum speedup. The current demonstration does not require quantum hardware or NNM.

---

ATHENA is an attempt to engineer not just a more capable model, but a more systematic process for improving models.
