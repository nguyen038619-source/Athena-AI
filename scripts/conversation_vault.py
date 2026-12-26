#!/usr/bin/env python3
"""Small, lossless public-chat vault. No application/session database scraping."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import gzip
import json
import os
from pathlib import Path
import re
import tarfile
import tempfile
from zoneinfo import ZoneInfo

DEFAULT_ROOT = Path(__file__).resolve().parents[1] / "conversation_vault"
VERSION = 1


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def now(): return datetime.now(timezone.utc).isoformat()


def read_json(path):
    path = Path(path)
    if any(p.name == ".env" or p.name.startswith(".env.") for p in (path, path.resolve())):
        raise ValueError("SECRET_FILE_REFUSED")
    if path.stat().st_size > 32*1024*1024: raise ValueError("IMPORT_TOO_LARGE")
    return json.loads(path.read_text())


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if any(p.is_symlink() for p in (path, *path.parents)): raise ValueError("SYMLINK_REFUSED")
    if path.exists() and path.read_bytes() == data: return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data); stream.flush(); os.fsync(stream.fileno())
        except BaseException: tmp.unlink(missing_ok=True); raise
    os.replace(tmp, path)


@contextmanager
def locked(root):
    root = Path(root).absolute()
    if any(p.is_symlink() for p in (root, *root.parents)): raise ValueError("SYMLINK_REFUSED")
    root.mkdir(parents=True, exist_ok=True)
    if any((root/name).is_symlink() for name in ("daily", "archives", ".lock")): raise ValueError("SYMLINK_REFUSED")
    with (root/".lock").open("a+b") as stream:
        stream.write(b"0"); stream.flush(); stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX)
        yield root


def redact(text):
    patterns = [r"(?i)\bBearer\s+[A-Za-z0-9_.~+/=-]{12,}",
                r"\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|ak_athena_[A-Za-z0-9_]{20,})\b",
                r"(?is)-----BEGIN [^-\n]*PRIVATE KEY-----.*?-----END [^-\n]*PRIVATE KEY-----",
                r'''(?i)(?:api[_-]?key|password|access[_-]?token|client[_-]?secret)\s*[=:]\s*["']?[A-Za-z0-9_/+.-]{12,}''']
    original = text
    for pattern in patterns: text = re.sub(pattern, "[REDACTED_SECRET]", text)
    return text, text != original


def date_string(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value): raise ValueError("INVALID_DATE")
    datetime.strptime(value, "%Y-%m-%d")
    return value


def daily_paths(root, date):
    date_string(date)
    return root/"daily"/(date+".chat.jsonl.gz"), root/"daily"/(date+".work.json")


def load_messages(path):
    if not path.exists(): return []
    if any(p.is_symlink() for p in (path, *path.parents)): raise ValueError("SYMLINK_REFUSED")
    with gzip.open(path, "rt", encoding="utf-8") as stream: return [json.loads(line) for line in stream if line.strip()]


def ingest(root, payload, tz_name):
    tz = ZoneInfo(tz_name); captured = payload.get("captured_at", now())
    by_date = {}; skipped = 0
    for item in payload["messages"]:
        # Only user and public assistant message bodies; never reasoning/tool records.
        if item.get("role") not in {"user", "assistant"} or item.get("phase") not in {"user", "commentary", "final_answer", "final"}:
            skipped += 1; continue
        for key in ("thread_id", "message_id", "turn_id", "text"):
            if not isinstance(item.get(key), str): raise ValueError("INVALID_PUBLIC_MESSAGE")
        timestamp = item.get("turn_started_at")
        day = (datetime.fromtimestamp(timestamp, tz).date().isoformat() if isinstance(timestamp, (int, float)) else
               datetime.fromisoformat(captured).astimezone(tz).date().isoformat())
        text, was_redacted = redact(item["text"])
        row = {k: item[k] for k in ("thread_id", "turn_id", "message_id", "message_order", "role", "phase", "turn_started_at", "turn_completed_at", "attachments") if k in item}
        row.update(schema_version=VERSION, text=text, redacted=was_redacted,
                   timestamp_precision="turn_boundary" if timestamp is not None else "capture_only")
        by_date.setdefault(day, []).append(row)
    added = 0
    for day, incoming in sorted(by_date.items()):
        path, work_path = daily_paths(root, day)
        rows = {(m["thread_id"], m["message_id"]): m for m in load_messages(path)}
        for row in incoming:
            key = (row["thread_id"], row["message_id"])
            if key not in rows: added += 1
            rows[key] = row
        ordered = sorted(rows.values(), key=lambda r: (r.get("turn_started_at") or 0, r["turn_id"], r.get("message_order", 0), r["message_id"]))
        atomic(path, gzip.compress(("\n".join(canonical(r) for r in ordered)+"\n").encode(), mtime=0))
        work = read_json(work_path) if work_path.exists() else {"schema_version": VERSION, "date": day, "timezone": tz_name, "work": []}
        work["conversation"] = {"messages": len(ordered), "users": sum(r["role"] == "user" for r in ordered),
                                "assistants": sum(r["role"] == "assistant" for r in ordered), "last_capture_at": captured,
                                "threads": payload.get("threads", []), "coverage": "Accessible ATHENA public messages only; active turns are incomplete until next capture."}
        atomic(work_path, (json.dumps(work, ensure_ascii=False, indent=2, allow_nan=False)+"\n").encode())
    return {"added_messages": added, "days": sorted(by_date), "excluded_nonpublic_items": skipped}


def record(root, entry, tz_name):
    required = {"id", "date", "status", "summary"}
    allowed = required | {"files", "validation", "limitations", "next_actions", "evidence", "commit", "source", "updated_at"}
    if not isinstance(entry, dict) or required-set(entry) or set(entry)-allowed: raise ValueError("INVALID_WORK_RECORD")
    date_string(entry["date"])
    if entry["status"] not in {"completed", "in_progress", "blocked", "pending", "reported"}: raise ValueError("INVALID_WORK_STATUS")
    serialized, redacted = redact(canonical(entry))
    entry = json.loads(serialized)
    _, path = daily_paths(root, entry["date"])
    work = read_json(path) if path.exists() else {"schema_version": VERSION, "date": entry["date"], "timezone": tz_name, "work": []}
    rows = {r["id"]: r for r in work["work"]}; rows[entry["id"]] = entry
    work["work"] = list(rows.values())
    atomic(path, (json.dumps(work, ensure_ascii=False, indent=2, allow_nan=False)+"\n").encode())
    return {"work_records": len(rows), "redacted": redacted}


def compact(root, current_month):
    """Pack completed months only; verify every member before removing daily copies."""
    if not re.fullmatch(r"\d{4}-\d{2}", current_month): raise ValueError("INVALID_MONTH")
    months = {}
    for path in (root/"daily").glob("*"):
        if path.is_symlink(): raise ValueError("SYMLINK_REFUSED")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.(?:chat\.jsonl\.gz|work\.json)", path.name) and path.name[:7] < current_month:
            months.setdefault(path.name[:7], []).append(path)
    archived = []
    for month, paths in sorted(months.items()):
        destination = root/"archives"/(month+".tar.gz"); destination.parent.mkdir(exist_ok=True)
        existing = {}
        if destination.exists():
            with tarfile.open(destination, "r:gz") as archive:
                for member in archive.getmembers():
                    if not member.isfile() or Path(member.name).name != member.name: raise ValueError("INVALID_ARCHIVE")
                    existing[member.name] = archive.extractfile(member).read()
        existing.update({p.name: p.read_bytes() for p in paths})
        fd, temporary = tempfile.mkstemp(dir=destination.parent); os.close(fd)
        temp = Path(temporary)
        try:
            import io
            with tarfile.open(temp, "w:gz") as archive:
                for name, data in sorted(existing.items()):
                    info = tarfile.TarInfo(name); info.size = len(data); info.mode = 0o600
                    archive.addfile(info, io.BytesIO(data))
            with tarfile.open(temp, "r:gz") as archive:
                for name, data in existing.items():
                    if archive.extractfile(name).read() != data: raise ValueError("ARCHIVE_VERIFICATION_FAILED")
            os.replace(temp, destination)
            for path in paths: path.unlink()
            archived.append(month)
        finally: temp.unlink(missing_ok=True)
    return {"archived_months": archived}


def stats(root):
    paths = [p for p in root.rglob("*") if p.is_file() and not p.name.startswith(".")]
    return {"files": len(paths), "stored_bytes": sum(p.stat().st_size for p in paths),
            "daily_chat_files": len(list((root/"daily").glob("*.chat.jsonl.gz"))),
            "monthly_archives": len(list((root/"archives").glob("*.tar.gz")))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--timezone", default="Asia/Saigon")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("ingest", "record"):
        p = sub.add_parser(name); p.add_argument("--input", type=Path, required=True)
    p = sub.add_parser("show"); p.add_argument("date")
    p = sub.add_parser("compact"); p.add_argument("--before", help="Archive months before YYYY-MM; defaults to current month")
    sub.add_parser("stats")
    args = parser.parse_args()
    try:
        with locked(args.root) as root:
            if args.command == "ingest": result = ingest(root, read_json(args.input), args.timezone)
            elif args.command == "record": result = record(root, read_json(args.input), args.timezone)
            elif args.command == "compact": result = compact(root, args.before or datetime.now(ZoneInfo(args.timezone)).strftime("%Y-%m"))
            elif args.command == "show":
                chat, work = daily_paths(root, args.date)
                archive_path = root/"archives"/(args.date[:7]+".tar.gz")
                if not chat.exists() and not work.exists() and archive_path.exists():
                    with tarfile.open(archive_path, "r:gz") as archive:
                        members = {m.name: m for m in archive.getmembers() if m.isfile()}
                        if chat.name in members:
                            for line in gzip.decompress(archive.extractfile(members[chat.name]).read()).decode().splitlines(): print(line)
                        if work.name in members: print(canonical({"work": json.loads(archive.extractfile(members[work.name]).read())}))
                else:
                    for row in load_messages(chat): print(canonical(row))
                    if work.exists(): print(canonical({"work": read_json(work)}))
                return 0
            else: result = stats(root)
        print(json.dumps(result)); return 0
    except (OSError, ValueError) as error:
        print(json.dumps({"error": type(error).__name__, "message": str(error)[:160]})); return 1


if __name__ == "__main__": raise SystemExit(main())
