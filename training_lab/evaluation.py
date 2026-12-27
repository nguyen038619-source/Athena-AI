"""Sealed final-test policy and receipts, excluded from development feedback."""
from pathlib import Path
import sqlite3
from contextlib import closing
from .contracts import VERSION, beneath, canonical, digest, fields, identifier, read
from .storage import atomic, now


class ProtectedEvaluation:
    def __init__(self, state_root, evaluation_root):
        self.root = Path(state_root).resolve()/"protected_evaluation"
        self.root.mkdir(parents=True, exist_ok=True)
        self.evaluation_root = Path(evaluation_root).resolve()
        if self.root.is_relative_to(self.evaluation_root) or self.evaluation_root.is_relative_to(self.root):
            raise ValueError("PROTECTED_ROOT_MUST_BE_SEPARATE")
        self.db = self.root/"receipts.sqlite3"
        if self.db.is_symlink(): raise ValueError("SYMLINK_REFUSED")
        with closing(sqlite3.connect(self.db)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS protocols(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS claims(subject TEXT, checkpoint TEXT, protocol TEXT, status TEXT NOT NULL,
                  payload TEXT NOT NULL, PRIMARY KEY(subject,checkpoint,protocol));
                CREATE TRIGGER IF NOT EXISTS immutable_protocol_update BEFORE UPDATE ON protocols BEGIN SELECT RAISE(ABORT,'IMMUTABLE_PROTOCOL'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_protocol_delete BEFORE DELETE ON protocols BEGIN SELECT RAISE(ABORT,'IMMUTABLE_PROTOCOL'); END;
            """)

    def register(self, body):
        fields(body, ("protocol_id", "path", "split"))
        identifier(body["protocol_id"])
        if body["split"] != "protected_test": raise ValueError("PROTECTED_SPLIT_REQUIRED")
        path = beneath(self.evaluation_root, body["path"])
        value = read(path)
        fields(value, ("schema_version", "tasks"))
        if value["schema_version"] != VERSION or not isinstance(value["tasks"], list) or not 1 <= len(value["tasks"]) <= 64:
            raise ValueError("INVALID_PROTECTED_PROTOCOL")
        from codejudge.judging import ProblemSpec
        ids = []
        for task in value["tasks"]:
            fields(task, ("id", "family", "skill_ids", "prompt", "license", "problem"))
            identifier(task["id"]); identifier(task["family"]); ids.append(task["id"])
            if task["license"] not in {"owned", "MIT", "Apache-2.0", "CC0-1.0", "BSD-3-Clause"}: raise ValueError("PROTECTED_LICENSE_REQUIRED")
            ProblemSpec.from_dict(task["problem"])
        if len(ids) != len(set(ids)): raise ValueError("DUPLICATE_PROTECTED_TASK")
        record = dict(body, schema_version=VERSION, hash=digest(value), tasks=len(ids), registered_at=now())
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("INSERT INTO protocols VALUES(?,?)", (body["protocol_id"], canonical(record)))
        return {k:v for k,v in record.items() if k != "path"}

    def protocol(self, protocol_id):
        identifier(protocol_id)
        with closing(sqlite3.connect(self.db)) as db:
            row = db.execute("SELECT payload FROM protocols WHERE id=?", (protocol_id,)).fetchone()
        if not row: raise ValueError("PROTECTED_PROTOCOL_NOT_REGISTERED")
        from .contracts import loads
        record = loads(row[0]); value = read(beneath(self.evaluation_root, record["path"]))
        if digest(value) != record["hash"]: raise ValueError("PROTECTED_PROTOCOL_CHANGED")
        return record, value

    def claim(self, *, model_id, checkpoint_id, protocol_id, expected_hash):
        identifier(model_id); identifier(checkpoint_id)
        protocol, _ = self.protocol(protocol_id)
        if expected_hash != protocol["hash"]: raise ValueError("STALE_PROTECTED_APPROVAL")
        payload = {"schema_version": VERSION, "model_id": model_id, "checkpoint_id": checkpoint_id,
                   "protocol_id": protocol_id, "protocol_hash": protocol["hash"], "split": "protected_test",
                   "claimed_at": now(), "feedback_allowed": False}
        try:
            with closing(sqlite3.connect(self.db)) as db, db:
                db.execute("INSERT INTO claims VALUES(?,?,?,?,?)", (model_id, checkpoint_id, protocol_id, "claimed", canonical(payload)))
        except sqlite3.IntegrityError as error: raise ValueError("PROTECTED_EVALUATION_ALREADY_CLAIMED") from error
        return payload

    def complete(self, claim, result):
        if not isinstance(result, dict) or not isinstance(result.get("metrics"), dict): raise ValueError("INVALID_PROTECTED_RESULT")
        from .comparison import validate_results
        _, protocol = self.protocol(claim["protocol_id"])
        validate_results(result, [t["id"] for t in protocol["tasks"]])
        receipt = dict(claim, completed_at=now(), status="completed", metrics=result["metrics"],
                       attribution="model_only_fixed_decoding", feedback_allowed=False)
        # Store only task identifiers/verdicts; never final prompts/expected outputs in run artifacts.
        receipt["outcomes"] = [{"task_id": r["task_id"], "valid": r["valid"], "passed": r["passed"]} for r in result.get("tasks", [])]
        with closing(sqlite3.connect(self.db)) as db, db:
            changed = db.execute("UPDATE claims SET status='completed',payload=? WHERE subject=? AND checkpoint=? AND protocol=? AND status='claimed'",
                (canonical(receipt), claim["model_id"], claim["checkpoint_id"], claim["protocol_id"])).rowcount
            if changed != 1: raise ValueError("PROTECTED_RECEIPT_ALREADY_FINAL")
        atomic(self.root/(digest([claim["model_id"], claim["checkpoint_id"], claim["protocol_id"]])+".json"), receipt)
        return receipt

    def fail(self, claim, code):
        receipt = dict(claim, status="failed", error=code, completed_at=now(), feedback_allowed=False, metrics=None)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE claims SET status='failed',payload=? WHERE subject=? AND checkpoint=? AND protocol=? AND status='claimed'",
                (canonical(receipt), claim["model_id"], claim["checkpoint_id"], claim["protocol_id"]))
        return receipt
