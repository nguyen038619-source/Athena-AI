"""Lab-owned development feedback through the existing statistical engine APIs.

This adapter stores metadata only. It never copies prompts/tests/answers, writes
the externally configured read-only knowledge ledger, changes mathematical
policies, starts training, or promotes controller weights.
"""
from contextlib import closing
from dataclasses import asdict, is_dataclass, replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import threading

from . import integrations  # Enable existing local package imports.
from .contracts import canonical, digest, identifier
from athena_knowledge import KnowledgeRuntime, Scope, Task, Taxonomy
from athena_knowledge.contracts import now
from athena_knowledge.integration import from_codejudge, validate_codejudge


VERSION = "1.0.0"
CONCLUSIVE = {"accepted", "wrong_answer", "compile_failure", "runtime_error", "timeout", "memory_limit", "output_limit"}


def _timestamp(value=None):
    if value is None: return now()
    if not isinstance(value, str): raise ValueError("UTC_TIMESTAMP_REQUIRED")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None: raise ValueError("UTC_TIMESTAMP_REQUIRED")
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _isolation_verified(capability):
    from codejudge.isolation import REQUIRED_GUARANTEES
    if is_dataclass(capability): capability = asdict(capability)
    if not isinstance(capability, dict) or capability.get("available") is not True:
        raise ValueError("EMPIRICAL_ISOLATION_ATTESTATION_REQUIRED")
    if not isinstance(capability.get("runner"), str) or capability["runner"] in {"", "none"}:
        raise ValueError("EMPIRICAL_ISOLATION_ATTESTATION_REQUIRED")
    guarantees = capability.get("guarantees")
    if not isinstance(guarantees, (list, tuple, set, frozenset)) or any(not isinstance(g, str) for g in guarantees):
        raise ValueError("EMPIRICAL_ISOLATION_ATTESTATION_REQUIRED")
    if not REQUIRED_GUARANTEES <= set(guarantees): raise ValueError("EMPIRICAL_ISOLATION_ATTESTATION_REQUIRED")
    return {"runner": capability["runner"], "version": capability.get("version"), "guarantees": sorted(guarantees)}


class FeedbackBridge:
    def __init__(self, lab_state_root):
        root = Path(lab_state_root).absolute()
        if any(p.is_symlink() for p in (root, *root.parents)): raise ValueError("SYMLINK_REFUSED")
        self.root = root/"feedback"
        if self.root.is_symlink(): raise ValueError("SYMLINK_REFUSED")
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.ledger = self.root/"knowledge.sqlite3"
        self.metadata = self.root/"feedback.sqlite3"
        if self.ledger.is_symlink() or self.metadata.is_symlink(): raise ValueError("SYMLINK_REFUSED")
        self.lock = threading.RLock()
        with closing(sqlite3.connect(self.metadata)) as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS tickets(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, result_hash TEXT NOT NULL, payload TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS batches(id TEXT PRIMARY KEY, result_hash TEXT NOT NULL, observed_at TEXT NOT NULL, received_at TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS experiences(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
              CREATE TRIGGER IF NOT EXISTS immutable_tickets_update BEFORE UPDATE ON tickets BEGIN SELECT RAISE(ABORT,'IMMUTABLE_FEEDBACK'); END;
              CREATE TRIGGER IF NOT EXISTS immutable_tickets_delete BEFORE DELETE ON tickets BEGIN SELECT RAISE(ABORT,'IMMUTABLE_FEEDBACK'); END;
              CREATE TRIGGER IF NOT EXISTS immutable_receipts_update BEFORE UPDATE ON receipts BEGIN SELECT RAISE(ABORT,'IMMUTABLE_FEEDBACK'); END;
              CREATE TRIGGER IF NOT EXISTS immutable_receipts_delete BEFORE DELETE ON receipts BEGIN SELECT RAISE(ABORT,'IMMUTABLE_FEEDBACK'); END;
              CREATE TRIGGER IF NOT EXISTS immutable_batches_update BEFORE UPDATE ON batches BEGIN SELECT RAISE(ABORT,'IMMUTABLE_FEEDBACK'); END;
              CREATE TRIGGER IF NOT EXISTS immutable_batches_delete BEFORE DELETE ON batches BEGIN SELECT RAISE(ABORT,'IMMUTABLE_FEEDBACK'); END;
              CREATE TRIGGER IF NOT EXISTS immutable_experiences_update BEFORE UPDATE ON experiences BEGIN SELECT RAISE(ABORT,'IMMUTABLE_FEEDBACK'); END;
              CREATE TRIGGER IF NOT EXISTS immutable_experiences_delete BEFORE DELETE ON experiences BEGIN SELECT RAISE(ABORT,'IMMUTABLE_FEEDBACK'); END;
            """)
        self.metadata.chmod(0o600)

    def _get(self, table, ident):
        with closing(sqlite3.connect(self.metadata)) as db:
            row = db.execute("SELECT payload FROM "+table+" WHERE id=?", (ident,)).fetchone()
        return json.loads(row[0]) if row else None

    def _ticket(self, ident):
        identifier(ident)
        ticket = self._get("tickets", ident)
        if ticket is None: raise ValueError("FEEDBACK_TICKET_NOT_FOUND")
        return ticket

    @staticmethod
    def _task(row, reference_id, mode):
        if not isinstance(row, dict): raise ValueError("INVALID_FEEDBACK_TASK")
        if row.get("split", "development") not in {"development", "synthetic"}:
            raise ValueError("PROTECTED_OR_NONDEVELOPMENT_FEEDBACK_REFUSED")
        if row.get("split") == "synthetic" and mode != "synthetic": raise ValueError("FEEDBACK_MODE_MISMATCH")
        ident, family, skills = row.get("id"), row.get("family"), row.get("skill_ids")
        identifier(ident); identifier(family)
        if not isinstance(skills, list) or not skills: raise ValueError("FEEDBACK_SKILLS_REQUIRED")
        for skill in skills:
            # Reuse the knowledge contract's dotted capability namespace.
            from athena_knowledge.contracts import identifier as knowledge_identifier
            knowledge_identifier(skill)
        mapping = {"id": ident, "family": family, "skill_ids": skills, "reference": reference_id, "mode": mode}
        return Task(ident, tuple(skills), family, reference_distribution_id=reference_id,
                    mapping_version="lab-map-"+digest(mapping)[:16],
                    mapping_source="synthetic" if mode == "synthetic" else "dataset",
                    split="synthetic" if mode == "synthetic" else "development", approved=True)

    @staticmethod
    def _register(runtime, tasks):
        taxonomies = [r["payload"] for r in runtime.events() if r["kind"] == "taxonomy"]
        known = {r[0]: tuple(r) for r in taxonomies[-1]["skills"]} if taxonomies else {}
        for task in tasks:
            for skill in task.skill_ids:
                known.setdefault(skill, (skill, None, "Operator-declared development capability; cause of failure is not established."))
        skills = tuple(known[k] for k in sorted(known))
        runtime.register_taxonomy(Taxonomy("lab-skills-"+digest(skills)[:16], skills))
        for task in tasks: runtime.register_task_mapping(task)

    def precommit(self, *, run_id, branch, model_id, checkpoint_id, role, tasks, mode,
                  protocol_id="paired-greedy-v1", reference_id="development-v1"):
        """Commit real policy forecasts before invoking the generation/evaluation worker."""
        for value in (run_id, model_id, protocol_id, reference_id): identifier(value)
        from athena_knowledge.contracts import identifier as knowledge_identifier
        knowledge_identifier(checkpoint_id)
        if branch not in {"baseline", "candidate"} or role not in {"student", "controller"}: raise ValueError("INVALID_FEEDBACK_ROLE_OR_BRANCH")
        if mode not in {"synthetic", "empirical"}: raise ValueError("INVALID_FEEDBACK_MODE")
        if not isinstance(tasks, list) or not 1 <= len(tasks) <= 64: raise ValueError("INVALID_FEEDBACK_TASK_COUNT")
        mapped = [self._task(row, reference_id, mode) for row in tasks]
        if len({t.task_id for t in mapped}) != len(mapped): raise ValueError("DUPLICATE_FEEDBACK_TASK")
        scope = Scope(model_id, checkpoint_id, "lab-"+role+"-greedy-v1", protocol_id, reference_id, mode=mode)
        identity = {"run_id": run_id, "branch": branch, "role": role, "scope": asdict(scope), "tasks": [asdict(t) for t in mapped]}
        ticket_id = "feedback-"+digest(identity)[:32]
        with self.lock:
            saved = self._get("tickets", ticket_id)
            if saved: return dict(saved, status="duplicate")
            forecasts = []
            with KnowledgeRuntime(self.ledger) as runtime:
                self._register(runtime, mapped)
                events = runtime.events()
                for task in mapped:
                    attempt = "lab-attempt-"+digest([ticket_id, task.task_id])[:24]
                    expected_id = "lab-forecast-"+digest([ticket_id, task.task_id])[:24]
                    old = next((r["payload"] for r in events if r["kind"] == "expectation" and r["record_id"] == expected_id), None)
                    forecast = old or runtime.predict(scope, task, attempt, expectation_id=expected_id)
                    forecasts.append({"task_id": task.task_id, "attempt_id": attempt, "expectation_id": expected_id,
                                      "created_at": forecast["created_at"], "forecasts": forecast["forecasts"]})
            ticket = json.loads(canonical(dict(identity, schema_version=VERSION, ticket_id=ticket_id, created_at=now(), forecasts=forecasts)))
            with closing(sqlite3.connect(self.metadata)) as db, db:
                db.execute("INSERT INTO tickets VALUES(?,?)", (ticket_id, canonical(ticket)))
            return dict(ticket, status="committed")

    def ingest(self, ticket_id, results, *, isolation=None, observed_at=None, received_at=None):
        """Ingest development report contracts; an attestation is a trusted-worker input."""
        with self.lock:
            ticket = self._ticket(ticket_id)
            if not isinstance(results, dict) or not isinstance(results.get("tasks"), list): raise ValueError("INVALID_FEEDBACK_RESULTS")
            if any(not isinstance(row, dict) for row in results["tasks"]): raise ValueError("INVALID_FEEDBACK_RESULTS")
            if results.get("metrics", {}).get("fixture") is not (ticket["scope"]["mode"] == "synthetic"):
                raise ValueError("FEEDBACK_MODE_MISMATCH")
            expected = [t["task_id"] for t in ticket["tasks"]]
            if [r.get("task_id") for r in results["tasks"]] != expected: raise ValueError("FEEDBACK_TASK_SET_MISMATCH")
            normalized = []; attestation = None
            for row in results["tasks"]:
                if not isinstance(row.get("report"), dict): raise ValueError("FEEDBACK_REPORT_REQUIRED")
                report = validate_codejudge(row["report"])
                if not isinstance(row.get("code"), str) or hashlib.sha256(row["code"].encode()).hexdigest() != report["source_hash"]:
                    raise ValueError("FEEDBACK_SOURCE_HASH_MISMATCH")
                verdicts = [r["run"]["verdict"] for r in report["test_results"]]
                if ticket["scope"]["mode"] == "empirical" and any(v in CONCLUSIVE for v in verdicts): attestation = _isolation_verified(isolation)
                normalized.append({"task_id": row["task_id"], "report": report, "valid": row.get("valid"), "passed": row.get("passed")})
            result_hash = digest(normalized)
            with closing(sqlite3.connect(self.metadata)) as db:
                saved = db.execute("SELECT result_hash,payload FROM receipts WHERE id=?", (ticket_id,)).fetchone()
            if saved:
                if saved[0] != result_hash: raise ValueError("CONFLICTING_FEEDBACK_REPLAY")
                return dict(json.loads(saved[1]), status="duplicate")
            with closing(sqlite3.connect(self.metadata)) as db:
                batch = db.execute("SELECT result_hash,observed_at,received_at FROM batches WHERE id=?", (ticket_id,)).fetchone()
            if batch:
                if batch[0] != result_hash: raise ValueError("CONFLICTING_FEEDBACK_REPLAY")
                observed, received = batch[1:]
            else: observed, received = _timestamp(observed_at), _timestamp(received_at)
            if observed <= ticket["created_at"]: raise ValueError("FORECAST_NOT_BEFORE_OBSERVATION")
            scope = Scope.from_dict(ticket["scope"])
            evidence_ids, impressions, outcomes = [], [], []
            incoming = []
            for raw_task, row, forecast in zip(ticket["tasks"], normalized, ticket["forecasts"]):
                task = Task.from_dict(raw_task)
                evidence = from_codejudge(row["report"], scope, task, forecast["attempt_id"], observed_at=observed, received_at=received,
                                          source_ref="lab-"+ticket["branch"], fixture=scope.mode == "synthetic")
                evidence = replace(evidence, expectation_id=forecast["expectation_id"], problem_family_id=task.group_id,
                                   provenance=evidence.provenance+(("run_id", ticket["run_id"]), ("subject_role", ticket["role"])),
                                   training_export_eligible=False)
                if type(row["valid"]) is not bool or row["valid"] != (evidence.value is not None): raise ValueError("FEEDBACK_RESULT_CONTRADICTION")
                if evidence.value is None:
                    if row["passed"] is not None: raise ValueError("FEEDBACK_RESULT_CONTRADICTION")
                elif type(row["passed"]) is not bool or row["passed"] != bool(evidence.value): raise ValueError("FEEDBACK_RESULT_CONTRADICTION")
                incoming.append(evidence)
            if not batch:
                # Stable batch times make interrupted multi-record ingestion replayable.
                with closing(sqlite3.connect(self.metadata)) as db, db:
                    db.execute("INSERT INTO batches VALUES(?,?,?,?)", (ticket_id, result_hash, observed, received))
            with KnowledgeRuntime(self.ledger) as runtime:
                for evidence in incoming:
                    runtime.ingest(evidence)
                    evidence_ids.append(evidence.evidence_id); outcomes.append(evidence.value)
                    impressions.append(runtime.get_impression(evidence.evidence_id))
                profile = runtime.profile(scope)
                replay = runtime.replay()
            valid = [v for v in outcomes if v is not None]
            receipt = {"schema_version": VERSION, "ticket_id": ticket_id, "role": ticket["role"], "scope": ticket["scope"],
                       "evidence_ids": evidence_ids, "impressions": impressions, "profile": profile,
                       "measured": {"evaluated": len(outcomes), "valid": len(valid), "passing": sum(valid),
                                    "correctness_rate": sum(valid)/len(valid) if valid else None},
                       "outcomes": dict(zip(expected, outcomes)), "replay_matches": replay["matches_persisted"],
                       "isolation": attestation,
                       "training_eligible": False, "neural_weight_update": False, "recorded_at": received}
            receipt = json.loads(canonical(receipt))
            with closing(sqlite3.connect(self.metadata)) as db, db:
                db.execute("INSERT INTO receipts VALUES(?,?,?)", (ticket_id, result_hash, canonical(receipt)))
            return dict(receipt, status="committed")

    def context(self, ticket_id):
        """Return only the role/checkpoint scope selected by this ticket."""
        with self.lock:
            ticket = self._ticket(ticket_id); receipt = self._get("receipts", ticket_id)
            with KnowledgeRuntime(self.ledger) as runtime: profile = runtime.profile(Scope.from_dict(ticket["scope"]))
            return json.loads(canonical({"schema_version": VERSION, "ticket_id": ticket_id, "role": ticket["role"], "scope": ticket["scope"],
                    "status": "observed" if receipt else "forecast_only", "profile": profile,
                    "evidence_ids": receipt["evidence_ids"] if receipt else [],
                    "impressions": receipt["impressions"] if receipt else [], "forecasts": ticket["forecasts"],
                    "source_split": "development", "neural_weight_update": False}))

    def experience(self, *, run_id, controller_id, baseline_ticket_id, candidate_ticket_id, plan_id):
        """Conservative controller-experience metadata; never a fine-tuning command."""
        for value in (run_id, controller_id, plan_id): identifier(value)
        with self.lock:
            baseline, candidate = self._ticket(baseline_ticket_id), self._ticket(candidate_ticket_id)
            left, right = self._get("receipts", baseline_ticket_id), self._get("receipts", candidate_ticket_id)
            if not left or not right: raise ValueError("OBSERVED_FEEDBACK_REQUIRED")
            if (baseline["run_id"] != run_id or candidate["run_id"] != run_id or baseline["branch"] != "baseline" or candidate["branch"] != "candidate" or
                baseline["role"] != "student" or candidate["role"] != "student" or baseline["tasks"] != candidate["tasks"]):
                raise ValueError("INCOMPARABLE_CONTROLLER_EXPERIENCE")
            for key in ("subject_model_id", "evaluation_protocol_id", "reference_distribution_id", "mode"):
                if baseline["scope"][key] != candidate["scope"][key]: raise ValueError("INCOMPARABLE_CONTROLLER_EXPERIENCE")
            if controller_id == baseline["scope"]["subject_model_id"]: raise ValueError("CONTROLLER_MUST_BE_SEPARATE")
            comparable = left["measured"]["valid"] == right["measured"]["valid"] == len(baseline["tasks"])
            entry = {"schema_version": VERSION, "run_id": run_id, "controller_id": controller_id, "plan_id": plan_id,
                     "baseline_ticket_id": baseline_ticket_id, "candidate_ticket_id": candidate_ticket_id,
                     "baseline_checkpoint": baseline["scope"]["checkpoint_id"], "candidate_checkpoint": candidate["scope"]["checkpoint_id"],
                     "source_evidence_ids": left["evidence_ids"]+right["evidence_ids"], "mode": baseline["scope"]["mode"],
                     "observed_development_delta": right["measured"]["correctness_rate"]-left["measured"]["correctness_rate"] if comparable else None,
                     "comparable": comparable, "training_eligible": False, "review_status": "human_review_required",
                     "causal_claim": False, "neural_weight_update": False,
                     "limitations": ["Held-out development outcomes are not automatically training data.", "Separate controller training and evaluation require explicit approval."]}
            ident = "experience-"+digest(entry)[:32]; entry["experience_id"] = ident
            saved = self._get("experiences", ident)
            if saved: return dict(saved, status="duplicate")
            entry["created_at"] = now()
            with closing(sqlite3.connect(self.metadata)) as db, db: db.execute("INSERT INTO experiences VALUES(?,?)", (ident, canonical(entry)))
            return dict(entry, status="committed")
