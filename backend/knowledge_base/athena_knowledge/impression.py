"""Independently callable statistical expectation/revision engine. No persistence or skill-engine imports."""
from dataclasses import asdict
from .contracts import Configuration, Evidence, Scope, Task, VERSION, digest
from .mathematics import Beta, Grid, discrete_kl, scores
from .evidence import DirectEvidenceGate, local_reasons


from .policies import initial, admissible, prediction, revision, state_key, state_payload, restore_state, snapshot_id


class ImpressionEngine:
    def __init__(self, configuration=Configuration()):
        self.configuration = configuration
        self.states = {}
        self._direct = DirectEvidenceGate(configuration.max_events)
        self._direct_records, self._direct_forecasts = {}, {}

    def get_distribution(self, scope, skill, policy):
        if policy not in self.configuration.policy_ids: raise ValueError("POLICY_NOT_ENABLED")
        return self.states.get(state_key(scope, skill, policy), initial(policy, self.configuration))

    def predict(self, scope, task, policy="beta_reference_v1"):
        if len(task.skill_ids) != 1: raise ValueError("MULTISKILL_PREDICTION_UNSUPPORTED")
        if scope.reference_distribution_id != task.reference_distribution_id or task.difficulty is not None and task.difficulty_anchor_id != scope.difficulty_anchor_id:
            raise ValueError("FORECAST_SCOPE_TASK_MISMATCH")
        if scope.metric_id != "correctness":
            return {"schema_version": VERSION, "policy": policy, "scope": asdict(scope), "task": asdict(task), "prior_id": None,
                    "prediction": {"type": "unavailable", "p": None}, "reason": "CONTINUOUS_PREDICTIVE_DISTRIBUTION_UNSUPPORTED", "assumptions": []}
        state = self.get_distribution(scope, task.skill_ids[0], policy)
        reason = admissible(policy, task)
        return {"schema_version": VERSION, "policy": policy, "scope": asdict(scope), "task": asdict(task), "prior_id": snapshot_id(state),
                "prediction": {"type": "bernoulli", "p": None if reason else prediction(state, policy, task)},
                "reason": reason, "assumptions": ["Declared observation channel and reference task distribution; conditional independence after grouping."]}

    def observe(self, evidence, expectation=None, reasons=None):
        if reasons is None:
            plan = self._direct.append(evidence)
            if plan is None: return self._direct_records[evidence.evidence_id]
            self._direct_forecasts[evidence.evidence_id] = expectation
            self.states = {}
            for row in plan:
                if "SUPERSEDED_BY_CORRECTION" in row["reasons"]: continue
                item = row["evidence"]
                self._direct_records[item.evidence_id] = self.observe(item, self._direct_forecasts.get(item.evidence_id), row["reasons"])
            return self._direct_records[evidence.evidence_id]
        reasons = tuple(dict.fromkeys(tuple(reasons)+tuple(local_reasons(evidence))))
        if evidence.scope.metric_id != "correctness":
            return [{"schema_version": VERSION, "evidence_id": evidence.evidence_id, "policy": policy, "scope": asdict(evidence.scope),
                "skill_id": evidence.task.skill_ids[0], "prior_id": None, "posterior_id": None, "eligible_for_update": False,
                "exclusion_reasons": list(reasons), "effective_weight": 0, "signal_probability": None, "forecast_status": "unavailable",
                "expectation_id": evidence.expectation_id, "forecast_reason": "CONTINUOUS_POSTERIOR_UNSUPPORTED", "scores": None,
                "realized_information_nats": None, "prior": None, "posterior": None, "lineage": list(evidence.parent_ids)+[evidence.evidence_id],
                "diagnostics": ["Continuous/censored metrics remain audit evidence; no binary likelihood or invented numeric zero."]} for policy in self.configuration.policy_ids]
        records = []
        for policy in self.configuration.policy_ids:
            skill = evidence.task.skill_ids[0]
            state = self.get_distribution(evidence.scope, skill, policy)
            exclusion = tuple(reasons) + ((admissible(policy, evidence.task),) if admissible(policy, evidence.task) else ())
            prior_id = snapshot_id(state)
            posterior, gain = state, 0.0
            if not exclusion:
                posterior, gain = revision(state, policy, evidence.task, evidence.value, self.configuration)
                self.states[state_key(evidence.scope, skill, policy)] = posterior
            forecast = expectation.get(policy) if expectation else None
            forecast_reason = "EXPECTATION_UNAVAILABLE"
            scored = None
            if forecast:
                forecast_reason = forecast.get("reason")
                if not forecast.get("timing_validated", False) and forecast_reason is None: forecast_reason = "UNCOMMITTED_PREDICTION"
                if forecast_reason is None and forecast["prediction"]["p"] is not None and evidence.value in (0, 1) and not reasons:
                    scored = scores(forecast["prediction"]["p"], evidence.value)
            records.append({"schema_version": VERSION, "evidence_id": evidence.evidence_id, "policy": policy, "scope": asdict(evidence.scope),
                "skill_id": skill, "prior_id": prior_id, "posterior_id": snapshot_id(posterior), "eligible_for_update": not exclusion,
                "exclusion_reasons": list(exclusion), "effective_weight": 0 if exclusion else 1,
                "signal_probability": evidence.task.signal_probability, "forecast_status": "committed_before_observation" if scored is not None else "unavailable",
                "expectation_id": forecast.get("expectation_id") if forecast else None, "forecast_reason": forecast_reason,
                "forecast_prior_id": forecast.get("prior_id") if forecast else None,
                "forecast_prior_differs_after_revision": bool(forecast and forecast.get("prior_id") != prior_id),
                "scores": scored, "realized_information_nats": gain if not exclusion else None,
                "prior": {"mean": state.mean, "variance": state.variance if isinstance(state, Beta) else state.summary()["variance"]},
                "posterior": {"mean": posterior.mean, "variance": posterior.variance if isinstance(posterior, Beta) else posterior.summary()["variance"]},
                "lineage": list(evidence.parent_ids)+[evidence.evidence_id],
                "diagnostics": ["KL measures belief revision, not beneficial neural learning.", "Signal probability models an independently declared contamination channel, not a surprise-based trust score."]})
        return records

    def get_state(self, scope, skill, policy="beta_reference_v1"):
        if scope.metric_id != "correctness": raise ValueError("UNSUPPORTED_PREDICTIVE_METRIC")
        state = self.get_distribution(scope, skill, policy)
        return {"policy": policy, "state_id": snapshot_id(state), "distribution": state.summary(), "owner": "ATHENA forecast belief about the measured student"}

    def compare_states(self, before, after):
        if type(before) is not type(after): raise ValueError("INCOMPATIBLE_DISTRIBUTIONS")
        return {"mean_change": after.mean-before.mean, "realized_information_nats": after.kl_from(before) if isinstance(after, Beta) else discrete_kl(after.log_masses, before.log_masses)}

    def serialize(self): return {key: state_payload(value) for key, value in sorted(self.states.items())}

    def restore(self, data): self.states = {key: restore_state(value) for key, value in data.items()}
