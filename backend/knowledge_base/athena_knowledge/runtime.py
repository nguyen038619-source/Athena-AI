"""Append-only SQLite evidence, atomic derived snapshots, immutable forecasts and deterministic replay."""
from dataclasses import asdict, replace
from pathlib import Path
import json
import sqlite3
from contextlib import closing
from .contracts import Configuration, Evidence, Scope, Task, Taxonomy, VERSION, canonical, digest, identifier, now, utc
from .evidence import evidence_plan, exportable
from .impression import ImpressionEngine
from .skill_gap import SkillGapEngine


class KnowledgeRuntime:
    def __init__(self, path, configuration=None, *, clock=None):
        p = Path(path)
        if any(name == ".env" or name.startswith(".env.") for name in (p.name, p.resolve().name)):
            raise ValueError("ENVIRONMENT_FILE_REFUSED")
        if p.exists() and not p.is_file(): raise ValueError("LEDGER_NOT_REGULAR_FILE")
        if p.exists() and p.stat().st_size:
            with closing(sqlite3.connect(f"file:{p.resolve()}?mode=ro", uri=True)) as connection:
                tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if not {"knowledge_meta", "events", "snapshots"} <= tables: raise ValueError("NOT_A_KNOWLEDGE_LEDGER")
        self.connection = sqlite3.connect(p, isolation_level=None, timeout=5)
        self.connection.execute("PRAGMA foreign_keys=ON")
        self.connection.execute("PRAGMA max_page_count=32768")
        self.connection.executescript('''
          CREATE TABLE IF NOT EXISTS knowledge_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
            record_id TEXT NOT NULL, payload TEXT NOT NULL, content_hash TEXT NOT NULL, UNIQUE(kind,record_id));
          CREATE TABLE IF NOT EXISTS snapshots(seq INTEGER PRIMARY KEY REFERENCES events(seq),
            payload TEXT NOT NULL, content_hash TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS impressions(evidence_id TEXT NOT NULL, revision INTEGER NOT NULL REFERENCES events(seq),
            payload TEXT NOT NULL, PRIMARY KEY(evidence_id, revision));
          CREATE TABLE IF NOT EXISTS rejections(seq INTEGER PRIMARY KEY AUTOINCREMENT, reason TEXT NOT NULL, input_hash TEXT NOT NULL);
          CREATE TRIGGER IF NOT EXISTS immutable_events_update BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT,'APPEND_ONLY_EVENTS'); END;
          CREATE TRIGGER IF NOT EXISTS immutable_events_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT,'APPEND_ONLY_EVENTS'); END;
          CREATE TRIGGER IF NOT EXISTS immutable_snapshots_update BEFORE UPDATE ON snapshots BEGIN SELECT RAISE(ABORT,'APPEND_ONLY_SNAPSHOTS'); END;
          CREATE TRIGGER IF NOT EXISTS immutable_snapshots_delete BEFORE DELETE ON snapshots BEGIN SELECT RAISE(ABORT,'APPEND_ONLY_SNAPSHOTS'); END;
        ''')
        row = self.connection.execute("SELECT value FROM knowledge_meta WHERE key='configuration'").fetchone()
        if row:
            data = json.loads(row[0]); data["policy_ids"] = tuple(data["policy_ids"])
            saved = Configuration(**data)
            if configuration is not None and saved != configuration: raise ValueError("IMMUTABLE_CONFIGURATION_CONFLICT")
            self.configuration = saved
        else:
            self.configuration = configuration or Configuration()
            self.connection.execute("INSERT INTO knowledge_meta VALUES('configuration',?)", (canonical(asdict(self.configuration)),))
        self.clock, self.simulated_clock = clock or now, clock is not None
        self._verify_events()

    def close(self): self.connection.close()

    def __enter__(self): return self

    def __exit__(self, *_): self.close()

    def _verify_events(self):
        for kind, record_id, payload, content_hash in self.connection.execute("SELECT kind,record_id,payload,content_hash FROM events ORDER BY seq"):
            if digest(json.loads(payload)) != content_hash: raise ValueError("LEDGER_CONTENT_HASH_MISMATCH")

    def events(self):
        return [{"seq": seq, "kind": kind, "record_id": record_id, "payload": json.loads(payload)} for seq, kind, record_id, payload in self.connection.execute("SELECT seq,kind,record_id,payload FROM events ORDER BY seq")]

    def _taxonomy(self, events):
        rows = [row["payload"] for row in events if row["kind"] == "taxonomy"]
        if not rows: return Taxonomy()
        data = rows[-1]
        return Taxonomy(data["version"], tuple(tuple(r) for r in data["skills"]), tuple(tuple(r) for r in data["prerequisites"]))

    def _engines(self, saved=None, events=()):
        impression = ImpressionEngine(self.configuration)
        skills = SkillGapEngine(self.configuration, self._taxonomy(events))
        if saved:
            impression.restore(saved["impression"]); skills.restore(saved["skills"])
        return impression, skills

    def _latest(self):
        row = self.connection.execute("SELECT payload,content_hash FROM snapshots ORDER BY seq DESC LIMIT 1").fetchone()
        if not row: return None
        value = json.loads(row[0])
        if digest(value) != row[1]: raise ValueError("DERIVED_SNAPSHOT_HASH_MISMATCH")
        return value

    @staticmethod
    def _target(scope, task, attempt): return digest([asdict(scope), task.task_id, attempt])

    def register_taxonomy(self, taxonomy):
        return self._append("taxonomy", taxonomy.version, asdict(taxonomy))

    def register_task_mapping(self, task):
        _, skills = self._engines(events=self.events())
        skills.register_task_mapping(task)
        return self._append("task", self._task_id(task), asdict(task))

    @staticmethod
    def _task_id(task): return "mapping-"+digest([task.task_id, task.mapping_version])[:32]

    def _registered(self, task, events):
        payloads = [r["payload"] for r in events if r["kind"] == "task" and r["record_id"] == self._task_id(task)]
        if not payloads: raise ValueError("TASK_MAPPING_NOT_REGISTERED")
        if canonical(payloads[-1]) != canonical(asdict(task)): raise ValueError("TASK_MAPPING_CONFLICT")

    def predict(self, scope, task, attempt_id, expectation_id=None):
        identifier(attempt_id)
        if self.simulated_clock and scope.mode != "synthetic": raise ValueError("SIMULATED_CLOCK_REQUIRES_SYNTHETIC_SCOPE")
        events = self.events(); self._registered(task, events)
        target = self._target(scope, task, attempt_id)
        for row in events:
            if row["kind"] == "evidence":
                e = Evidence.from_dict(row["payload"])
                if self._target(e.scope, e.task, e.attempt_id) == target: raise ValueError("TARGET_ALREADY_OBSERVED")
        if any(r["kind"] == "expectation" and r["payload"]["target_key"] == target for r in events): raise ValueError("TARGET_FORECAST_ALREADY_COMMITTED")
        engine, _ = self._engines(self._latest(), events)
        forecasts = {p: engine.predict(scope, task, p) for p in self.configuration.policy_ids}
        record = {"schema_version": VERSION, "expectation_id": expectation_id or "forecast-"+target[:24], "target_key": target,
            "scope": asdict(scope), "task": asdict(task), "attempt_id": attempt_id, "created_at": self.clock(),
            "mode": "prequential", "clock_scope": "synthetic_operator_clock" if self.simulated_clock else "system_utc", "forecasts": forecasts}
        utc(record["created_at"]); identifier(record["expectation_id"])
        known_times = [utc(r["payload"]["received_at"]) for r in events if r["kind"] == "evidence"] + [utc(r["payload"]["created_at"]) for r in events if r["kind"] == "expectation"]
        if known_times and utc(record["created_at"]) < max(known_times): raise ValueError("FORECAST_CLOCK_PRECEDES_KNOWN_EVIDENCE")
        self._append("expectation", record["expectation_id"], record)
        return record

    def _forecasts(self, evidence, events, evidence_seq):
        if not evidence.expectation_id: return None
        row = next((r for r in events if r["kind"] == "expectation" and r["record_id"] == evidence.expectation_id), None)
        reason = None
        if row is None: reason = "EXPECTATION_NOT_FOUND"
        elif row["seq"] >= evidence_seq or utc(row["payload"]["created_at"]) >= utc(evidence.observed_at): reason = "FORECAST_NOT_BEFORE_OBSERVATION"
        elif row["payload"]["target_key"] != self._target(evidence.scope, evidence.task, evidence.attempt_id) or canonical(row["payload"]["task"]) != canonical(asdict(evidence.task)): reason = "FORECAST_CONTEXT_MISMATCH"
        output = {}
        for policy in self.configuration.policy_ids:
            item = dict(row["payload"]["forecasts"][policy]) if row else {"prediction": {"type": "bernoulli", "p": None}}
            item["expectation_id"] = evidence.expectation_id
            if reason: item["reason"] = reason
            item["timing_validated"] = reason is None
            output[policy] = item
        return output

    def _reduce(self, events, saved=None, incremental=False):
        plan, applied = evidence_plan(events)
        prior_applied = tuple(saved.get("applied_ids", ())) if saved else ()
        # Only append-only, eligibility-preserving evidence uses incremental statistics.
        use_incremental = incremental and saved is not None and applied[:len(prior_applied)] == prior_applied and len(applied)-len(prior_applied) <= 1
        # Any changed dependence/taint/correction or skipped event's active status forces a clean reduction.
        prior_raw = saved.get("raw_ids", []) if saved else []
        active_rows = [r for r in plan if "SUPERSEDED_BY_CORRECTION" not in r["reasons"]]
        raw_ids = [r["evidence"].evidence_id for r in active_rows]
        if raw_ids[:len(prior_raw)] != prior_raw: use_incremental = False
        statuses = {r["evidence"].evidence_id: list(r["reasons"]) for r in active_rows}
        if saved and any(statuses.get(key) != value for key, value in saved.get("plan_status", {}).items()): use_incremental = False
        impression, skills = self._engines(saved if use_incremental else None, events)
        records = []
        selected = active_rows[len(prior_raw):] if use_incremental else active_rows
        seqs = {r["record_id"]: r["seq"] for r in events if r["kind"] == "evidence"}
        for row in selected:
            e = row["evidence"]
            forecasts = self._forecasts(e, events, seqs[e.evidence_id])
            impression_records = impression.observe(e, forecasts, row["reasons"])
            skills.observe(e, row["reasons"])
            records.append((e.evidence_id, {"schema_version": VERSION, "evidence_id": e.evidence_id, "impressions": impression_records,
                "diagnostic_hypotheses": skills.diagnose(e), "reasons": list(row["reasons"]), "tainted": row["tainted"]}))
        state = {"schema_version": VERSION, "configuration_id": digest(asdict(self.configuration)), "taxonomy_version": self._taxonomy(events).version,
                 "task_registry_hash": digest([r["payload"] for r in events if r["kind"] == "task"]), "applied_ids": list(applied), "raw_ids": raw_ids, "plan_status": statuses,
                 "impression": impression.serialize(), "skills": skills.serialize()}
        return state, records

    def _append(self, kind, record_id, payload, failpoint=False):
        identifier(record_id)
        serialized, content_hash = canonical(payload), digest(payload)
        try:
            self.connection.execute("BEGIN IMMEDIATE")
            duplicate = self.connection.execute("SELECT content_hash FROM events WHERE kind=? AND record_id=?", (kind, record_id)).fetchone()
            if duplicate:
                if duplicate[0] != content_hash: raise ValueError("CONFLICTING_RECORD_ID")
                self.connection.execute("ROLLBACK")
                return {"status": "duplicate", "record_id": record_id}
            if self.connection.execute("SELECT COUNT(*) FROM events").fetchone()[0] >= self.configuration.max_events: raise ValueError("LEDGER_EVENT_BUDGET_EXCEEDED")
            if kind == "evidence":
                current = {r["record_id"]: Evidence.from_dict(r["payload"]) for r in self.events() if r["kind"] == "evidence"}
                incoming = Evidence.from_dict(payload)
                if any(parent not in current for parent in incoming.parent_ids): raise ValueError("MISSING_EVIDENCE_PARENT")
                if incoming.supersedes and any(e.supersedes == incoming.supersedes for e in current.values()): raise ValueError("CORRECTION_ALREADY_SUPERSEDED")
            cursor = self.connection.execute("INSERT INTO events(kind,record_id,payload,content_hash) VALUES(?,?,?,?)", (kind, record_id, serialized, content_hash))
            sequence = cursor.lastrowid
            if failpoint: raise RuntimeError("CONTROLLED_TRANSACTION_FAILURE")
            events = self.events()
            saved = self._latest()
            if saved is not None and kind in {"expectation", "intervention", "proposal"}:
                state, records = saved, []
            else:
                state, records = self._reduce(events, saved, incremental=kind == "evidence")
            for evidence_id, record in records:
                self.connection.execute("INSERT INTO impressions VALUES(?,?,?)", (evidence_id, sequence, canonical(record)))
            self.connection.execute("INSERT INTO snapshots VALUES(?,?,?)", (sequence, canonical(state), digest(state)))
            self.connection.execute("COMMIT")
            return {"status": "committed", "sequence": sequence, "record_id": record_id, "snapshot_id": digest(state)}
        except Exception:
            if self.connection.in_transaction: self.connection.execute("ROLLBACK")
            raise

    def ingest(self, evidence, *, failpoint=False):
        try:
            return self._ingest(evidence, failpoint=failpoint)
        except (ValueError, KeyError, TypeError) as error:
            # Only typed, validated metadata is hashed; rejected payloads are never logged.
            reason = str(error)
            if not reason.isupper() or len(reason) > 128: reason = "INVALID_EVIDENCE"
            self.reject(reason, digest(evidence.to_dict()) if isinstance(evidence, Evidence) else "untyped")
            raise

    def _ingest(self, evidence, *, failpoint=False):
        if not isinstance(evidence, Evidence): raise ValueError("TYPED_EVIDENCE_REQUIRED")
        events = self.events(); self._registered(evidence.task, events)
        previous = {r["record_id"]: Evidence.from_dict(r["payload"]) for r in events if r["kind"] == "evidence"}
        if any(parent not in previous for parent in evidence.parent_ids): raise ValueError("MISSING_EVIDENCE_PARENT")
        if evidence.supersedes:
            old = previous[evidence.supersedes]
            if old.scope != evidence.scope or old.task != evidence.task or old.attempt_id != evidence.attempt_id: raise ValueError("CORRECTION_SCOPE_MISMATCH")
            if any(e.supersedes == evidence.supersedes and e.evidence_id != evidence.evidence_id for e in previous.values()): raise ValueError("CORRECTION_ALREADY_SUPERSEDED")
        if evidence.expectation_id is None:
            target = self._target(evidence.scope, evidence.task, evidence.attempt_id)
            forecast = next((r["record_id"] for r in events if r["kind"] == "expectation" and r["payload"]["target_key"] == target), None)
            evidence = replace(evidence, expectation_id=forecast)
        return self._append("evidence", evidence.evidence_id, evidence.to_dict(), failpoint)

    def get_impression(self, evidence_id, audit=False):
        replacement = next((r["record_id"] for r in self.events() if r["kind"] == "evidence" and r["payload"].get("supersedes") == evidence_id), None)
        if replacement and not audit: return {"evidence_id": evidence_id, "status": "superseded", "superseded_by": replacement}
        row = self.connection.execute("SELECT payload FROM impressions WHERE evidence_id=? ORDER BY revision DESC LIMIT 1", (evidence_id,)).fetchone()
        if not row: raise ValueError("IMPRESSION_NOT_FOUND_OR_SUPERSEDED")
        result = json.loads(row[0])
        if result["tainted"] and not audit: return {"evidence_id": evidence_id, "status": "restricted_audit_only"}
        return result

    def profile(self, scope, targets=None):
        _, skills = self._engines(self._latest(), self.events())
        return skills.assess(scope, targets)

    def propose_assessment(self, scope, candidates, budget, **kwargs):
        events = self.events()
        for task in candidates: self._registered(task, events)
        plan, _ = evidence_plan(events)
        embargoed = {r["evidence"].task.task_id for r in plan if r["tainted"]}
        candidates = [replace(task, approved=False) if task.task_id in embargoed else task for task in candidates]
        _, skills = self._engines(self._latest(), events)
        result = skills.propose_assessment(scope, candidates, budget, **kwargs)
        result["knowledge_snapshot_id"] = digest(self.snapshot())
        result["configuration_id"] = digest(asdict(self.configuration))
        result["candidate_pool_hash"] = digest([asdict(task) for task in candidates])
        self._append("proposal", "proposal-"+digest(result)[:32], result)
        return result

    def snapshot(self): return self._latest() or self._reduce(self.events())[0]

    def replay(self):
        state, _ = self._reduce(self.events())
        return {"schema_version": VERSION, "snapshot_id": digest(state), "matches_persisted": canonical(state) == canonical(self.snapshot()), "state": state}

    def get_history(self, scope, skill):
        return [{"sequence": seq, "snapshot_id": content_hash} for seq, payload, content_hash in self.connection.execute("SELECT seq,payload,content_hash FROM snapshots ORDER BY seq") if any(key.startswith(scope.key+":"+skill+":") for key in json.loads(payload)["skills"]["states"])]

    def get_state(self, scope, skill, policy="beta_reference_v1"):
        engine, _ = self._engines(self._latest(), self.events())
        return engine.get_state(scope, skill, policy)

    def reject(self, reason, input_hash):
        if self.connection.in_transaction: raise ValueError("REJECTION_DURING_TRANSACTION")
        self.connection.execute("INSERT INTO rejections(reason,input_hash) VALUES(?,?)", (reason, input_hash))

    def scientific_report(self):
        plan, _ = evidence_plan(self.events())
        latest = []
        for row in plan:
            if row["reasons"]: continue
            record = self.get_impression(row["evidence"].evidence_id)
            latest.extend(record.get("impressions", []))
        policies = []
        for policy in self.configuration.policy_ids:
            records = [r for r in latest if r["policy"] == policy and r["scores"] is not None]
            policies.append({"policy": policy, "scored_prequential_observations": len(records),
                "mean_brier": sum(r["scores"]["brier"] for r in records)/len(records) if records else None,
                "mean_log_loss": sum(r["scores"]["log_loss"] for r in records if r["scores"]["log_loss"] is not None)/len([r for r in records if r["scores"]["log_loss"] is not None]) if any(r["scores"]["log_loss"] is not None for r in records) else None})
        return {"schema_version": VERSION, "kind": "scientific_audit_summary", "snapshot_id": digest(self.snapshot()), "policies": policies,
                "limitations": ["Only active, eligible, independent evidence with genuinely precommitted forecasts is scored.", "This does not establish student improvement or causal training effects."]}

    def export(self):
        rows, _ = evidence_plan(self.events())
        all_evidence = [r["evidence"] for r in rows]
        return {"schema_version": VERSION, "kind": "metadata_only_human_review_candidates", "records": [{"evidence_id": e.evidence_id, "source_ref": e.source_ref,
            "content_hash": e.content_hash, "task_id": e.task.task_id, "skill_ids": list(e.task.skill_ids), "license_status": e.license_status, "parent_ids": list(e.parent_ids)}
            for e in all_evidence if not next(r["tainted"] for r in rows if r["evidence"].evidence_id == e.evidence_id) and exportable(e, all_evidence)], "execution": "no_training_or_source_export"}

    def record_intervention_outcome(self, record):
        required = {"schema_version", "experience_id", "mode", "starting_checkpoint", "candidate_checkpoint", "protocol_id", "baseline", "candidate", "matched_control", "cost", "parent_ids"}
        if not isinstance(record, dict) or set(record) != required or record["schema_version"] != VERSION: raise ValueError("INVALID_INTERVENTION_CONTRACT")
        if record["mode"] != "synthetic": raise ValueError("NON_SYNTHETIC_INTERVENTION_UNSUPPORTED_IN_THIS_PHASE")
        for key in ("experience_id", "starting_checkpoint", "candidate_checkpoint", "protocol_id"): identifier(record[key])
        from .mathematics import finite
        finite(record["baseline"], 0, 1); finite(record["candidate"], 0, 1); finite(record["cost"], 0)
        if type(record["matched_control"]) is not bool: raise ValueError("MATCHED_CONTROL_FLAG_REQUIRED")
        if any(p not in {r["record_id"] for r in self.events() if r["kind"] == "evidence"} for p in record["parent_ids"]): raise ValueError("MISSING_INTERVENTION_PARENT")
        self._append("intervention", record["experience_id"], record)
        return {"status": "recorded", "delta": record["candidate"]-record["baseline"], "causal_claim": False, "execution": "none"}
