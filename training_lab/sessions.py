"""Saved chats: one private JSON file per chat, on this device only."""
import datetime
import json
import os
from pathlib import Path
import re
import tempfile

CHAT_ID = re.compile(r"\d{8}-\d{6}-\d{6}")


def shorten(text, limit=40):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit-1].rstrip()+"\u2026"


def valid(chat):
    return (isinstance(chat, dict) and isinstance(chat.get("title"), str) and isinstance(chat.get("updated"), str) and isinstance(chat.get("messages"), list)
            and all(isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("text"), str) for m in chat["messages"]))


class Sessions:
    def __init__(self, folder): self.folder = Path(folder)

    def path(self, chat_id):
        if not CHAT_ID.fullmatch(chat_id): raise ValueError("CHAT_NOT_FOUND")
        return self.folder/(chat_id+".json")

    def new(self, message):
        return {"chat_id": datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"), "title": shorten(re.sub(r"```\w*", " ", message)) or "Code", "updated": "", "messages": []}

    def load(self, chat_id):
        try: chat = json.loads(self.path(chat_id).read_text(encoding="utf8"))
        except (OSError, ValueError, RecursionError): chat = None
        if not valid(chat): raise ValueError("CHAT_NOT_FOUND")
        return dict(chat, chat_id=chat_id)

    def save(self, chat):
        """Write a whole new file, then swap it in, so an interrupted save keeps the old chat."""
        chat = dict(chat, updated=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="microseconds"))
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        handle, name = tempfile.mkstemp(dir=self.folder, suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf8") as file: json.dump(chat, file)
            os.replace(name, self.path(chat["chat_id"]))
        except BaseException:
            Path(name).unlink(missing_ok=True); raise

    def list(self):
        rows = []
        for path in self.folder.glob("*.json") if self.folder.is_dir() else ():
            try: chat = self.load(path.stem)
            except ValueError: continue
            rows.append({key: chat[key] for key in ("chat_id", "title", "updated")})
        return sorted(rows, key=lambda row: (row["updated"], row["chat_id"]), reverse=True)

    def delete(self, chat_id):
        try: self.path(chat_id).unlink()
        except FileNotFoundError: raise ValueError("CHAT_NOT_FOUND") from None
