# Training Lab PC setup

No packages, model weights or container images were installed or downloaded by
this implementation. The development host is macOS, not the requested Windows
Ryzen/RTX 3060 Ti PC. GPU compatibility and throughput remain unverified.

The stdlib scaffold and CPU fixture need Python 3.10+ and the existing native
build. The local verification used Python 3.15.2. Use a separate Python 3.11 or
3.12 environment for evaluating optional ML packages on the PC, subject to their
actual supported versions. `training_lab/requirements-ml.txt` contains candidate
ranges, not a tested lock. Installing dependencies, acquiring weights and
provisioning an image are explicit operator setup steps.

On a verified native or WSL2 GPU worker, inspect actual CUDA visibility before
requesting `device: cuda`. The runtime records `torch.cuda.is_available`, device
name, device memory and installed package versions. It fails if CUDA is requested
but absent. CUDA allocator usage is capped where supported. The target's nominal
8 GB VRAM is not evidence of passthrough or sufficient free memory. Teacher and
student loads are serialized. QLoRA and automatic OOM retries are not implemented.

Verify PyTorch/CUDA using the [official installation selector](https://pytorch.org/get-started/locally/).
Adapter configuration and serialization follow the
[PEFT model contract](https://huggingface.co/docs/peft/package_reference/peft_model).
Those references do not establish that these candidate package versions have
been tested together on the PC.

Prepare a workspace with sibling directories:

```text
lab-workspace/
  models/          # authorized safetensors models + tokenizer + config
  data/            # approved records and independent CodeJudge reports
  evaluation/      # protected task specifications, outside writable runs
  state/           # supervisor database and runs
```

For scaffold use, this implemented command creates an owned synthetic fixture:

```sh
python3 -m training_lab init-fixture --workspace .athena/lab-workspace
```

For a real student, put an already authorized trainable Transformers checkpoint
under `models/<name>`; GGUF is refused. Register using JSON fields `model_id`,
`path` (relative to models), `license`, `provenance`, `backend: local_peft` and
optional `role: student`. A teacher uses `role: teacher` with another model ID
and `teacher_id` in the experiment configuration. Only local loading is enabled;
custom remote model code is disabled and safetensors are required.

The isolated judge needs a separately provisioned Linux Docker image containing
`python3`, a working daemon, seccomp and cgroup v2 enforcement. Use its immutable
`sha256:...` image ID with `launch --image`. The lab never pulls images. The
capability probe must pass on the actual PC before dynamic evaluation is enabled.
Docker's enforcement options are described in the
[official run reference](https://docs.docker.com/reference/cli/docker/container/run/).
Container compatibility and cleanup need a real PC smoke test before a live demo.

Launch the local gateway and supervisor together after bootstrapping KeyForge
through the existing setup workflow:

```sh
python3 -m training_lab launch --workspace .athena/lab-workspace --gateway build/athena-gateway --gateway-state .athena
```

On Windows, use the built gateway executable path. The native UI/CLI uses its
existing credential store or `ATHENA_API_KEY`; the Python JSON client accepts
`ATHENA_API_KEY`. The launcher creates a separate random internal service token.
Standalone `serve` requires `ATHENA_LAB_TOKEN`; set the same token and
`ATHENA_LAB_PORT` in the gateway environment. Never place tokens in JSON configs.

Optional `--knowledge-ledger <existing.sqlite>` and
`--hardware-snapshot <existing.json>` use existing public contracts. No knowledge
ledger is created or changed. A teacher that cannot produce a valid plan must be
fixed or omitted for a new explicitly manual run; no automatic retry is attempted.
