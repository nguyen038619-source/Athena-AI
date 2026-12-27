"""Transactional state and events; immutable manifests and atomic artifact writes."""
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import threading
import uuid
from .contracts import VERSION, PHASES, TERMINAL, beneath, canonical, loads, read


def now():
    return datetime.now(timezone.utc).isoformat()


def atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or any(p.is_symlink() for p in path.parents): raise ValueError("SYMLINK_REFUSED")
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    with tmp.open("x", encoding="utf-8") as stream:
        stream.write(canonical(value)); stream.flush(); os.fsync(stream.fileno())
    os.replace(tmp, path)


class Store:
    def __init__(self, root):
        original = Path(root).absolute()
        if any(p.is_symlink() for p in (original, *original.parents)): raise ValueError("SYMLINK_REFUSED")
        original.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.root = original.resolve()
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.root / "lab.sqlite", check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS models(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events(run TEXT, seq INTEGER, payload TEXT NOT NULL, PRIMARY KEY(run,seq));
            CREATE TRIGGER IF NOT EXISTS immutable_events_update BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT,'APPEND_ONLY_EVENTS'); END;
            CREATE TRIGGER IF NOT EXISTS immutable_events_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT,'APPEND_ONLY_EVENTS'); END;
            CREATE TRIGGER IF NOT EXISTS immutable_models_update BEFORE UPDATE ON models BEGIN SELECT RAISE(ABORT,'IMMUTABLE_MODEL_REGISTRY'); END;
            CREATE TRIGGER IF NOT EXISTS immutable_models_delete BEFORE DELETE ON models BEGIN SELECT RAISE(ABORT,'IMMUTABLE_MODEL_REGISTRY'); END;
        """)

    def path(self, run_id, artifact=""):
        return beneath(self.root, "runs/" + run_id + ("/" + artifact if artifact else ""))

    def models(self):
        with self.lock: return [loads(r[0]) for r in self.db.execute("SELECT payload FROM models ORDER BY id")]

    def model(self, model_id):
        with self.lock:
            row = self.db.execute("SELECT payload FROM models WHERE id=?", (model_id,)).fetchone()
            if row is None: raise ValueError("MODEL_NOT_REGISTERED")
            return loads(row[0])

    def register(self, record):
        with self.lock, self.db:
            self.db.execute("INSERT INTO models VALUES(?,?)", (record["model_id"], canonical(record)))
        return record

    def list(self):
        with self.lock: return [loads(r[0]) for r in self.db.execute("SELECT payload FROM runs ORDER BY rowid DESC LIMIT 100")]

    def get(self, run_id):
        with self.lock:
            row = self.db.execute("SELECT payload FROM runs WHERE id=?", (run_id,)).fetchone()
            if row is None: raise ValueError("RUN_NOT_FOUND")
            return loads(row[0])

    def create(self, manifest):
        run_id = manifest["run_id"]
        self.path(run_id).mkdir(parents=True, exist_ok=False)
        atomic(self.path(run_id, "manifest.json"), manifest)
        run = {"schema_version": VERSION, "run_id": run_id, "state": "CREATED", "manifest": manifest,
               "plan": None, "approval": None, "metrics": [], "comparison": None, "error": None,
               "created_at": now(), "fixture": manifest["config"]["mode"] == "fixture", "resume_state": None}
        with self.lock, self.db:
            self.db.execute("INSERT INTO runs VALUES(?,?)", (run_id, canonical(run)))
            self._event(run, "run_created", {})
        return run

    def _event(self, run, kind, payload, artifacts=()):
        run_id = run["run_id"]
        seq = self.db.execute("SELECT COALESCE(MAX(seq),0)+1 FROM events WHERE run=?", (run_id,)).fetchone()[0]
        event = {"schema_version": VERSION, "run_id": run_id, "sequence": seq, "timestamp": now(),
                 "source": "supervisor", "type": kind, "state": run["state"], "payload": payload,
                 "artifact_ids": list(artifacts), "severity": "error" if run["state"] in {"FAILED", "BUDGET_EXCEEDED"} else "info",
                 "fixture": run["fixture"]}
        self.db.execute("INSERT INTO events VALUES(?,?,?)", (run_id, seq, canonical(event)))

    def update(self, run_id, kind, payload=None, state=None, artifacts=(), **changes):
        with self.lock, self.db:
            run = self.get(run_id)
            if state:
                old = run["state"]
                legal = old not in TERMINAL and (
                    state in {"CANCELLED", "FAILED", "BUDGET_EXCEEDED"} or
                    old in PHASES and old != "COMPLETE" and state == PHASES[PHASES.index(old)+1] or
                    state == "PAUSE_PENDING" and old in PHASES[:-1] or
                    old == "PAUSE_PENDING" and state == "PAUSED" or
                    old == "PAUSED" and state == run["resume_state"] or
                    old == "AWAITING_APPROVAL" and state == "PROPOSAL")
                if not legal: raise ValueError("ILLEGAL_STATE_TRANSITION")
                run["state"] = state
            run.update(changes)
            run["updated_at"] = now()
            self.db.execute("UPDATE runs SET payload=? WHERE id=?", (canonical(run), run_id))
            self._event(run, kind, payload or {}, artifacts)
        return run

    def events(self, run_id, after=0):
        self.get(run_id)
        with self.lock:
            return [loads(r[0]) for r in self.db.execute("SELECT payload FROM events WHERE run=? AND seq>? ORDER BY seq LIMIT 200", (run_id, after))]

    def visited(self, run_id):
        with self.lock: return {loads(r[0])["state"] for r in self.db.execute("SELECT payload FROM events WHERE run=?", (run_id,))}

    def export(self, run_id):
        with self.lock:
            return self._export(run_id)

    def _export(self, run_id):
        run = self.get(run_id)
        with self.lock:
            events = [loads(r[0]) for r in self.db.execute("SELECT payload FROM events WHERE run=? ORDER BY seq", (run_id,))]
        path = self.path(run_id, "events.jsonl")
        # SQLite is the append-only authority; exports are consistent snapshots.
        tmp = path.with_suffix(".tmp")
        with tmp.open("w") as stream:
            for event in events: stream.write(canonical(event)+"\n")
        os.replace(tmp, path)
        approvals = [e for e in events if e["type"] in {"plan_approved", "candidate_promoted", "plan_rejected"}]
        with self.path(run_id, "approvals.jsonl").open("w") as stream:
            for event in approvals: stream.write(canonical(event)+"\n")
        atomic(self.path(run_id, "report.json"), run)
        report = ("# Training Lab experiment\n\nRun: "+run_id+"\n\nState: "+run["state"]+"\n\n"+
                  ("SYNTHETIC FIXTURE\n\n" if run["fixture"] else "")+
                  "Mode: "+run["manifest"]["config"]["mode"]+"\n\nTeacher direction: "+
                  (run["plan"]["direction"] if run["plan"] else "not available")+"\n\n"+
                  "Comparison: "+canonical(run["comparison"])+"\n\nError: "+canonical(run["error"])+"\n\n"+
                  "Limitations:\n\n"+"\n".join("- "+v for v in run["manifest"]["limitations"])+"\n")
        folder = self.path(run_id, "comparison"); folder.mkdir(exist_ok=True)
        target = self.path(run_id, "comparison/report.md")
        tmp_report = target.with_suffix(".tmp")
        tmp_report.write_text(report); os.replace(tmp_report, target)
        return run
