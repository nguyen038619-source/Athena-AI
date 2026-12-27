# ATHENA conversation vault

Read [CURRENT.md](CURRENT.md) first. It is the short handoff for a new local or
cloud agent. Update it in place; do not create a handoff file for each session.

The private `daily/` directory contains at most two files per active day:

- `YYYY-MM-DD.chat.jsonl.gz`: losslessly compressed user messages and public
  assistant replies, including progress commentary, across accessible ATHENA chats.
- `YYYY-MM-DD.work.json`: work performed, checks and evidence, decisions,
  blockers, next steps, source coverage and message counts.

Completed months are packed into one verified `archives/YYYY-MM.tar.gz`. Nothing
is silently truncated to save space. Stable thread/message IDs deduplicate
repeated captures; concurrent writers use one lock. Historical claims remain
historical, even when a later message corrects them. CURRENT.md and current work
records must distinguish verified results from reported claims and pending work.

Raw transcripts, progress records, archives and the lock are Git-ignored. Only
this guide, the sanitized current handoff and the maintenance script are eligible
for normal commits. Never force-add raw chats or upload them without an explicit
request. Consequently a cloud checkout receives the handoff after it is pushed,
not the private transcript archive.

Capture public messages using the host app's `list_threads` / `read_thread` tools, only for
the ATHENA project or explicitly authorized conversation IDs. Paginate both
`page.nextCursor` (turns) and `nextItemCursor` (items); item-page responses have
top-level `items` and `turnId`. Whitelist `userMessage` and `agentMessage` with
public commentary/final phases. Never save reasoning, tool arguments/results,
system/developer messages, credentials or hidden application state. Do not scrape
session databases. Record inaccessible/truncated/active-turn coverage honestly;
an active reply is captured on the next maintenance pass. Attachment references
are stored, not image bytes or copied prompt/reference files. Turn timestamps
are not exact message timestamps and are marked accordingly.

Create a temporary JSON export outside the repository, with `captured_at`,
`threads` metadata/coverage and `messages`. Each public message includes
`thread_id`, `turn_id`, `message_id`, `role` (user/assistant), `phase`
(user/commentary/final_answer/final), `text`, optional Unix `turn_started_at` /
`turn_completed_at`, per-turn `message_order` and `attachments`. Then run:

```sh
python3 scripts/conversation_vault.py ingest --input /private/tmp/athena-public-chat.json
python3 scripts/conversation_vault.py record --input /private/tmp/athena-work.json
python3 scripts/conversation_vault.py show 2026-12-26
python3 scripts/conversation_vault.py compact
python3 scripts/conversation_vault.py stats
```

`record` upserts one JSON work item with `id`, `date`, `status`, `summary` and
optional `files`, `validation`, `limitations`, `next_actions`, `evidence`,
`commit`, `source`, `updated_at`. Status is completed/in_progress/blocked/
pending/reported. Reuse IDs for the same work item instead of duplicating notes.
Use the user's local date (currently Asia/Saigon). Remove temporary exports after
successful import. Secret redaction is a precaution, not a complete privacy audit.

Update after meaningful work and before handoff/end of session, at least once
per active day. A local daily maintenance schedule also refreshes accessible
ATHENA chats; it depends on the app/computer and chat tools being available.
The device-only schedule was created for 23:00 daily (Asia/Saigon).
Unavailable sources are recorded rather than reconstructed. This is explicit
project memory, not a promise of automatic context transfer between agents.
