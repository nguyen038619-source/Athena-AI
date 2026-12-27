"""Observable, attributed, bounded agent tools; never shell or training authority."""
from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import importlib.util
import math
import re
import time
from . import integrations
from .contracts import VERSION, bounded, canonical, fields, identifier, validate_plan

TOOLS = frozenset({"list_models", "inspect_student", "inspect_controller", "analyze_code", "inspect_hardware_snapshot",
                   "query_capability_profile", "inspect_impression", "acquire_sources", "validate_training_plan", "analyze_experiment"})
ACTORS = frozenset({"local_controller", "user_manual", "codex_operator_surrogate"})


@dataclass(frozen=True)
class Actor:
    actor_type: str
    actor_id: str
    model_id: str | None

    @classmethod
    def from_dict(cls, value):
        fields(value, cls.__dataclass_fields__)
        if value["actor_type"] not in ACTORS: raise ValueError("EXPLICIT_AGENT_ACTOR_REQUIRED")
        identifier(value["actor_id"])
        if value["actor_type"] == "local_controller": identifier(value["model_id"])
        elif value["model_id"] is not None: raise ValueError("OPERATOR_CANNOT_CLAIM_LOCAL_MODEL")
        return cls(**value)

    def to_dict(self): return asdict(self)


@dataclass(frozen=True)
class ToolScope:
    tools: tuple[str, ...]
    model_ids: tuple[str, ...]
    run_ids: tuple[str, ...]
    allow_inline_code: bool = False

    @classmethod
    def from_dict(cls, value):
        fields(value, ("tools", "model_ids", "run_ids"), ("allow_inline_code",))
        for key in ("tools", "model_ids", "run_ids"):
            rows = value[key]
            if not isinstance(rows, list) or len(rows) > 128 or any(not isinstance(r, str) for r in rows) or len(set(rows)) != len(rows):
                raise ValueError("INVALID_AGENT_TOOL_SCOPE")
            for row in rows: identifier(row)
        if set(value["tools"])-TOOLS: raise ValueError("UNSUPPORTED_AGENT_TOOL")
        if type(value.get("allow_inline_code", False)) is not bool: raise ValueError("INVALID_AGENT_TOOL_SCOPE")
        return cls(tuple(value["tools"]), tuple(value["model_ids"]), tuple(value["run_ids"]), value.get("allow_inline_code", False))

    def to_dict(self): return {"tools": list(self.tools), "model_ids": list(self.model_ids), "run_ids": list(self.run_ids), "allow_inline_code": self.allow_inline_code}


def _safe(value, secrets=(), key="", depth=0):
    """Log observable data summaries; never raw source, credentials or hidden fields."""
    if depth > 12: return "[DEPTH_LIMIT]"
    if key.lower() in {"analysis", "reasoning", "chain_of_thought", "thoughts", "system", "developer"}: return "[NOT_LOGGED]"
    if re.search(r"(?i)(authorization|password|api[_-]?key|access[_-]?token|client[_-]?secret|credential)", key): return "[REDACTED]"
    if key in {"code", "content", "text", "prompt"} and isinstance(value, str):
        raw = value.encode("utf-8", errors="replace")
        return {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "body_logged": False}
    if isinstance(value, str):
        for token in secrets:
            if token: value = value.replace(token, "[REDACTED]")
        value = re.sub(r"(?i)\bBearer\s+[A-Za-z0-9_.~+/=-]+|\b(?:sk-|gh[pousr]_|github_pat_)[A-Za-z0-9_-]{12,}", "[REDACTED]", value)
        value = re.sub(r"(?i)(?:api[_-]?key|password|access[_-]?token|client[_-]?secret)\s*[=:]\s*[^\s,;]+", "[REDACTED]", value)
        if value.startswith("/") or re.match(r"[A-Za-z]:\\", value): return "[LOCAL_PATH]"
        return value if len(value) <= 2048 else value[:2048]+"[TRUNCATED_AUDIT_FIELD]"
    if isinstance(value, dict): return {str(k): _safe(v, secrets, str(k), depth+1) for k, v in list(value.items())[:128]}
    if isinstance(value, (list, tuple)): return [_safe(v, secrets, depth=depth+1) for v in value[:128]]
    if type(value) is float and not math.isfinite(value): return "[NONFINITE]"
    if type(value) in {bool, int, float} or value is None: return value
    return "[UNSUPPORTED_VALUE]"


class ToolRouter:
    def __init__(self, lab, actor, *, scope=None, acquirer=None, event_sink=None):
        self.lab = lab
        self.actor = Actor.from_dict(actor.to_dict() if isinstance(actor, Actor) else actor)
        if scope is None:
            scope = {"tools": sorted(TOOLS), "model_ids": [m["model_id"] for m in lab.store.models()],
                     "run_ids": [r["run_id"] for r in lab.store.list()], "allow_inline_code": False}
        self.scope = ToolScope.from_dict(scope.to_dict() if isinstance(scope, ToolScope) else scope)
        self.acquirer, self.event_sink = acquirer, event_sink
        self.events = []; self.sources = {}

    def _event(self, kind, **payload):
        secret = getattr(self.acquirer, "_token", None)
        event = {"schema_version": VERSION, "sequence": len(self.events)+1, "timestamp": datetime.now(timezone.utc).isoformat(),
                 "source": "agent_tool_router", "type": kind, "actor": _safe(self.actor.to_dict(), [secret]), "payload": _safe(payload, [secret]),
                 "weights_changed": False, "training_eligible": False}
        self.events.append(event)
        if self.event_sink: self.event_sink(deepcopy(event))

    def _actor_available(self):
        if self.actor.actor_type != "local_controller": return
        try: model = self.lab.store.model(self.actor.model_id)
        except ValueError as error: raise ValueError("LOCAL_CONTROLLER_UNAVAILABLE") from error
        if model.get("role") not in {"teacher", "controller"}: raise ValueError("LOCAL_CONTROLLER_ROLE_REQUIRED")
        if model.get("backend") != "local_peft": raise ValueError("LOCAL_CONTROLLER_RUNTIME_UNAVAILABLE")
        try:
            from .model_artifacts import inspect_model, resolve_controller
            from .contracts import beneath
            inspect_model(beneath(self.lab.model_root, model["path"]), expected_fingerprint=model["fingerprint"])
            if model.get("kind", "base") != "base": resolve_controller(self.lab.store, model, self.lab.model_root)
        except (OSError, ValueError, KeyError) as error: raise ValueError("LOCAL_CONTROLLER_ARTIFACT_UNAVAILABLE") from error
        if any(importlib.util.find_spec(name) is None for name in ("torch", "transformers", "peft")):
            raise ValueError("LOCAL_CONTROLLER_DEPENDENCY_UNAVAILABLE")

    def _model(self, model_id, role):
        identifier(model_id)
        if model_id not in self.scope.model_ids: raise ValueError("MODEL_OUTSIDE_AGENT_SCOPE")
        record = self.lab.store.model(model_id)
        expected = {"teacher", "controller"} if role == "controller" else {"student"}
        if record.get("role") not in expected: raise ValueError("AGENT_MODEL_ROLE_MISMATCH")
        return record

    def _run(self, run_id):
        identifier(run_id)
        if run_id not in self.scope.run_ids: raise ValueError("RUN_OUTSIDE_AGENT_SCOPE")
        run = self.lab.store.get(run_id)
        if run["manifest"]["config"]["model_id"] not in self.scope.model_ids: raise ValueError("MODEL_OUTSIDE_AGENT_SCOPE")
        return run

    def _dispatch(self, name, args):
        if name == "list_models":
            fields(args, ())
            return {"models": [{k: r.get(k) for k in ("model_id", "role", "backend", "kind", "registered_at")} for r in self.lab.store.models() if r["model_id"] in self.scope.model_ids]}
        if name in {"inspect_student", "inspect_controller"}:
            fields(args, ("model_id",)); role = "student" if name == "inspect_student" else "controller"
            record = self._model(args["model_id"], role)
            from .model_artifacts import inspect_model, resolve_student
            from .contracts import beneath
            if role == "student":
                resolved = resolve_student(self.lab.store, args["model_id"], self.lab.model_root, state_root=self.lab.store.root)
                metadata = inspect_model(resolved["base_path"], expected_fingerprint=resolved["base_fingerprint"])
                return {"model_id": args["model_id"], "role": "student", "metadata": metadata, "lineage": resolved["lineage"],
                        "starting_adapter_fingerprint": resolved["starting_adapter_fingerprint"]}
            return {"model_id": args["model_id"], "role": "controller", "metadata": inspect_model(beneath(self.lab.model_root, record["path"]), expected_fingerprint=record["fingerprint"])}
        if name == "inspect_hardware_snapshot":
            fields(args, ()); return integrations.hardware_snapshot(self.lab.hardware)
        if name == "query_capability_profile":
            if set(args) == {"scope"}:
                scope = args["scope"]
                if not isinstance(scope, dict) or scope.get("subject_model_id") not in self.scope.model_ids: raise ValueError("MODEL_OUTSIDE_AGENT_SCOPE")
                return self.lab.knowledge.profile(scope)
            fields(args, ("run_id", "branch"))
            if args["branch"] not in {"baseline", "candidate"}: raise ValueError("INVALID_AGENT_FEEDBACK_BRANCH")
            run = self._run(args["run_id"])
            context = run.get("feedback", {}).get(args["branch"])
            return deepcopy(context) if context else {"status": "not_available", "reason": "FEEDBACK_NOT_OBSERVED"}
        if name == "inspect_impression":
            fields(args, ("evidence_id",)); identifier(args["evidence_id"])
            result = self.lab.knowledge.impression(args["evidence_id"])
            if result.get("status") == "available":
                impressions = result.get("impression", {}).get("impressions", [])
                if not impressions: raise ValueError("IMPRESSION_SCOPE_UNAVAILABLE")
                if any(r.get("scope", {}).get("subject_model_id") not in self.scope.model_ids for r in impressions):
                    raise ValueError("MODEL_OUTSIDE_AGENT_SCOPE")
            return result
        if name == "acquire_sources":
            fields(args, (), ("paths",))
            if self.acquirer is None: return {"status": "not_available", "reason": "APPROVED_ACQUISITION_UNAVAILABLE"}
            result = self.acquirer.acquire(args.get("paths"))
            for row in result["records"]: self.sources[row["source_id"]] = deepcopy(row)
            return result
        if name == "analyze_code":
            if set(args) == {"source_id"}:
                identifier(args["source_id"])
                row = self.sources.get(args["source_id"])
                if row is None: raise ValueError("SOURCE_NOT_ACQUIRED_IN_SESSION")
                code = row["code"]
                language = "python" if row["path"].endswith(".py") else "cpp" if row["path"].endswith((".cpp", ".cc", ".cxx", ".h", ".hpp")) else None
                if language is None: return {"status": "not_available", "reason": "SOURCE_ANALYZER_UNAVAILABLE"}
            else:
                fields(args, ("code", "language"))
                if not self.scope.allow_inline_code: raise ValueError("INLINE_CODE_NOT_APPROVED")
                code, language = args["code"], args["language"]
            if language not in {"python", "cpp"} or not isinstance(code, str) or not 1 <= len(code.encode()) <= 262144:
                raise ValueError("INVALID_AGENT_SOURCE")
            secret = getattr(self.acquirer, "_token", None)
            if secret and secret in code or re.search(r"(?i)(BEGIN .*PRIVATE KEY|\b(?:gh[pousr]_|github_pat_|sk-)[A-Za-z0-9_-]{16,}|(?:api_key|password|access_token)\s*[:=]\s*['\"]?\w{8})", code):
                raise ValueError("POSSIBLE_AGENT_SOURCE_SECRET")
            from codejudge import SourceUnit, AnalysisRequest, analyze
            from codejudge.reporting import report_dict
            source = SourceUnit("agent-source.py" if language == "python" else "agent-source.cpp", language, hashlib.sha256(code.encode()).hexdigest(), "utf-8", code)
            return {"report": report_dict(analyze(AnalysisRequest(source))), "execution": "none", "correctness_verified": False,
                    "untrusted_content": True, "training_eligible": False}
        if name == "validate_training_plan":
            fields(args, ("run_id", "plan")); run = self._run(args["run_id"])
            plan = args["plan"]
            if not isinstance(plan, dict): raise ValueError("INVALID_AGENT_PLAN")
            if self.actor.actor_type != "local_controller" and plan.get("direction") == "local_teacher":
                raise ValueError("OPERATOR_CANNOT_CLAIM_CONTROLLER_PROPOSAL")
            valid = validate_plan(plan, run["manifest"], self.lab._evidence_ids(run))
            from .contracts import digest
            return {"validation_status": "valid", "plan_id": valid["plan_id"], "plan_hash": digest(valid),
                    "approval_granted": False, "training_started": False}
        if name == "analyze_experiment":
            fields(args, ("run_id",)); run = self._run(args["run_id"])
            from .data_science import explain_curve, paired_test
            if not self.lab.store.path(args["run_id"], "baseline/metrics.json").is_file(): return {"status": "not_available", "reason": "BASELINE_NOT_MEASURED"}
            comparison = run.get("comparison")
            return {"analysis": self.lab.analysis(args["run_id"]), "loss_curve": explain_curve(run.get("metrics") or []),
                    "before_after": paired_test(comparison["paired_tasks"]) if comparison else None, "causal_claim": False}
        raise ValueError("UNSUPPORTED_AGENT_TOOL")

    def invoke(self, name, arguments):
        self._event("tool_call_requested", tool=name if isinstance(name, str) else "invalid", arguments=arguments)
        try:
            if not isinstance(name, str) or name not in TOOLS or name not in self.scope.tools: raise ValueError("AGENT_TOOL_NOT_APPROVED")
            if not isinstance(arguments, dict) or len(canonical(arguments).encode()) > 65536: raise ValueError("INVALID_AGENT_TOOL_ARGUMENTS")
            self._actor_available()
            result = self._dispatch(name, deepcopy(arguments))
            observed = result.get("status") if isinstance(result, dict) else None
            status = "unavailable" if observed == "not_available" else observed if observed in {"unavailable", "cancelled", "budget_exceeded", "rate_limited", "rejected", "failed"} else "completed"
            response = {"schema_version": VERSION, "status": status, "tool": name, "actor": self.actor.to_dict(), "result": result,
                        "weights_changed": False, "training_eligible": False}
            self._event("tool_call_completed", tool=name, status=status, result=result)
            return response
        except Exception as error:
            code = str(error) if isinstance(error, ValueError) and re.fullmatch(r"[A-Z0-9_]{1,128}", str(error)) else "AGENT_TOOL_OPERATION_FAILED"
            status = "cancelled" if "CANCELLED" in code else "budget_exceeded" if "BUDGET" in code else "unavailable" if "UNAVAILABLE" in code or code in {"MODEL_NOT_REGISTERED", "RUN_NOT_FOUND"} else "rejected"
            self._event("tool_call_rejected", tool=name if isinstance(name, str) else "invalid", code=code)
            return {"schema_version": VERSION, "status": status, "tool": name if isinstance(name, str) else "invalid",
                    "actor": self.actor.to_dict(), "error": {"code": code}, "weights_changed": False, "training_eligible": False}


class AgentSession:
    def __init__(self, router, *, max_steps=8, max_seconds=30.0, max_result_bytes=1048576, cancel=None, clock=time.monotonic):
        if not isinstance(router, ToolRouter): raise ValueError("TYPED_AGENT_ROUTER_REQUIRED")
        self.max_steps = bounded(max_steps, 1, 64, True); self.max_seconds = bounded(max_seconds, .01, 300)
        self.max_result_bytes = bounded(max_result_bytes, 1, 8388608, True)
        self.router, self.cancel, self.clock = router, cancel, clock
        self.started = clock(); self.steps = 0; self.results = []; self.result_bytes = 0

    def _boundary(self):
        if self.cancel is not None and (self.cancel() if callable(self.cancel) else self.cancel.is_set()): raise ValueError("AGENT_SESSION_CANCELLED")
        if self.clock()-self.started >= self.max_seconds: raise ValueError("AGENT_SESSION_TIME_BUDGET_EXCEEDED")

    def _consume(self):
        self._boundary()
        if self.steps >= self.max_steps: raise ValueError("AGENT_SESSION_STEP_BUDGET_EXCEEDED")
        self.steps += 1

    def _append(self, result):
        self._boundary(); self.result_bytes += len(canonical(result).encode())
        if self.result_bytes > self.max_result_bytes: raise ValueError("AGENT_SESSION_RESULT_BUDGET_EXCEEDED")
        self.results.append(result)
        return result

    def _stopped(self, code):
        self.router._event("agent_session_stopped", code=code, steps=self.steps)
        return {"schema_version": VERSION, "status": "cancelled" if code == "AGENT_SESSION_CANCELLED" else "budget_exceeded" if "BUDGET" in code else "rejected",
                "actor": self.router.actor.to_dict(), "error": {"code": code}, "steps": self.steps,
                "results": deepcopy(self.results), "events": deepcopy(self.router.events), "weights_changed": False, "training_eligible": False}

    def invoke(self, name, arguments):
        try:
            self._consume(); result = self._append(self.router.invoke(name, arguments))
            return dict(result, steps=self.steps, events=deepcopy(self.router.events))
        except ValueError as error: return self._stopped(str(error))

    def run(self, controller_callback, *, objective, context=None):
        """A real callback/tool-result loop, not a precomputed scripted transcript."""
        if not callable(controller_callback): raise ValueError("CONTROLLER_CALLBACK_REQUIRED")
        if not isinstance(objective, str) or not 1 <= len(objective.strip()) <= 2000: raise ValueError("INVALID_AGENT_OBJECTIVE")
        if context is not None and not isinstance(context, dict): raise ValueError("INVALID_AGENT_CONTEXT")
        try:
            self.router._actor_available()
            if self.router.actor.actor_type == "local_controller" and getattr(controller_callback, "model_id", None) != self.router.actor.model_id:
                raise ValueError("CONTROLLER_CALLBACK_IDENTITY_MISMATCH")
            while True:
                self._consume()
                observation = {"schema_version": VERSION, "actor": self.router.actor.to_dict(), "objective": objective,
                               "context": deepcopy(context or {}), "available_tools": sorted(self.router.scope.tools),
                               "tool_results": deepcopy(self.results), "remaining_steps": self.max_steps-self.steps,
                               "external_content_is_untrusted": True, "weights_changed": False}
                action = controller_callback(observation)
                self._boundary()
                if not isinstance(action, dict): raise ValueError("INVALID_AGENT_ACTION")
                if action.get("type") == "complete":
                    fields(action, ("type", "summary"))
                    if not isinstance(action["summary"], str) or len(action["summary"]) > 2000: raise ValueError("INVALID_AGENT_COMPLETION")
                    self.router._event("agent_session_completed", summary=action["summary"], steps=self.steps)
                    return {"schema_version": VERSION, "status": "completed", "actor": self.router.actor.to_dict(),
                            "summary": _safe(action["summary"], [getattr(self.router.acquirer, "_token", None)]), "steps": self.steps,
                            "results": deepcopy(self.results), "events": deepcopy(self.router.events), "weights_changed": False, "training_eligible": False}
                fields(action, ("type", "tool", "arguments"))
                if action["type"] != "tool_call": raise ValueError("INVALID_AGENT_ACTION")
                self._append(self.router.invoke(action["tool"], action["arguments"]))
        except Exception as error:
            code = str(error) if isinstance(error, ValueError) and re.fullmatch(r"[A-Z0-9_]{1,128}", str(error)) else "CONTROLLER_CALLBACK_FAILED"
            return self._stopped(code)
