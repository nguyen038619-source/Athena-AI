# Working contract: hackathon demo

Goal: a working demo of one idea. Skip anything that won't show in it.

## Architecture and coordination
- README.md is the current two-model, two-research-branch, two-learning-loop reference. Read docs/architecture/RECONCILIATION.md and conversation_vault/CURRENT.md; implementation status must come from code/tests, not the diagram.
- Keep controller proposals, immutable student bases, trusted runtime, independent evaluation and separately approved controller weight updates distinct. Preserve existing UI and statistical policies; label unavailable integrations honestly.
- Coordinator owns shared integration; workers use assigned branches/worktrees and disjoint files. Audit/fix existing code before delegating missing features. Never share writable runs/checkpoints or start unapproved GPU jobs.

## Stack
- Python: prototype and backend. Write it first.
- C++: port only hot spots, after the Python works and timing shows they're slow. Bind with pybind11. Keep the Python version and check both give the same output.
- Frontend: plain HTML, CSS, JS. No framework unless I ask.

## Save tokens
- Search (rg) before reading. Read only the lines you need.
- Edit with small diffs. Never reprint whole files.
- Run quiet commands. Show only errors and the last 20 lines.
- Repeating a task twice? Write a script and run that.
- Don't paste large data or logs into chat. Summarize with code.
- Replies: 5 lines max unless I ask. No recaps.

## Work
- Small step, run it, commit.
- Don't say it works unless you ran it.
- 2 failed fixes: stop, explain, offer another way.
- No new features in the last 25% of the time.
- Cache API responses so the demo runs offline. Label mock data.

## Secrets
- Never open, print, search or commit `.env` or `.env.*`. Need a variable name? Use `.env.example` (names only, no values).
- Never hardcode keys in code or frontend files.

## Repeated tasks
- Second time doing the same steps: save them in `scripts/`, list it under Commands below, and reuse it.
- If it needs judgment too, make a skill in `.claude/skills/<name>/SKILL.md`.

## Commands
- Rehearse the pipeline (no training): `python3 -m training_lab dry-run --workspace .athena/dry-run`
- Vault: `python3 scripts/conversation_vault.py --help` (ingest, record, show, compact, stats).

## Conversation vault (daily, all agents)
- On session start read `conversation_vault/CURRENT.md` and its `README.md`.
- After meaningful work, before handoff/end, and at least once per active day: archive accessible ATHENA user/public-assistant messages and update today's work JSON and CURRENT.md. The daily scheduled maintenance supplements this; it requires an available execution host.
- Use the vault script for stable-ID deduplication, compression and verified monthly packing. Keep two files/day, one archive/month and one rolling handoff; no per-message files or repeated summaries.
- Record work, decisions, actual checks/evidence, blockers, next actions and source coverage. Mark missing/truncated chats and historical claims honestly; never reconstruct unavailable conversation or claim unseen work.
- Never archive hidden reasoning, system/developer prompts, tool dumps, credentials, `.env` contents or attachment bytes. Keep raw chats/progress/archives private and Git-ignored; share only the sanitized handoff unless explicitly authorized.

## Setup (every new project, before any code)
Check first, skip what exists. Ask me before installing anything.
1. Tools: `git`, `gh`, `rg`, `python3`, a C++ compiler, `ccache`. Install missing ones with brew.
2. Token savers, once per machine:
   - `rtk gain` fails: `brew install rtk && rtk init -g`
   - caveman not in `claude plugin list`: `claude plugin marketplace add JuliusBrussee/caveman && claude plugin install caveman@caveman`
   - After either install, tell me to restart Claude Code.
3. No git repo: `git init`.
4. Before the first commit, make sure `.gitignore` has these lines (add, don't overwrite):
   `.env`, `.env.*`, `!.env.example`, `.venv/`, `__pycache__/`, `build/`, `node_modules/`, `.DS_Store`
5. Make sure `.claude/settings.json` denies `Read(./.env)` and `Read(./.env.*)` under `permissions.deny` (merge, don't overwrite).
6. If `.env` is already tracked: `git rm --cached .env`, and tell me to rotate the keys.
7. No remote (`git remote -v` is empty): ask me for a GitHub repo URL. If I have none, run `gh auth status` (ask me to run `gh auth login` if needed), then `gh repo create --private --source=. --remote=origin`.
8. Commit, then push with `git push -u origin HEAD`.

If a step fails, tell me and keep building.

## Efficiency
- Match the model to the task: cheap for small fixes, strong for architecture and hard bugs. Suggest a switch (`/model`) once; I decide.
- Debug narrowly: read the failing assertion and nearby code first. Don't rerun all tests without a change.
- No AI calls for deterministic work (parsing, math, routing, checks). Write code.
- Don't ask about trivial, easy-to-undo choices. Decide and say what you picked. Installs, deletes, spending and secrets still need my yes.
- Keep this file small: 80 lines max. If a new rule would pass that, tell me the line count and ask if I'm sure. Offer to merge or cut a rule instead.

## Prompt files
- Read user-provided prompt/reference files from their original location. Do not download, copy or save them into the ATHENA project folder unless I explicitly ask to include them. Use a temporary directory outside the project when needed. If saving a temporary prompt file inside ATHENA is unavoidable, delete it immediately after finishing implementation.

## AI model execution
- All work involving local AI models, including model downloads, loading, inference, fine-tuning and training, must run in the cloud. Local sessions must never download, load, run or train AI models on the user's computer. If cloud execution is unavailable, stop model execution work and report the blocker; never fall back to the local machine.
- This is the final standing-rule addition to this file; do not add further rules unless the user explicitly requests them.
