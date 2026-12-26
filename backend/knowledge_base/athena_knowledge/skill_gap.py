"""Independent capability view and exact finite assessment selection; no Impression private-state access."""
from dataclasses import asdict
import random
from .contracts import Configuration, Scope, Taxonomy, Task, VERSION
from .policies import initial, admissible, revision, state_key, state_payload, restore_state
from .mathematics import Beta, Grid, finite, wilson
from .evidence import DirectEvidenceGate, local_reasons


class SkillGapEngine:
    def __init__(self, configuration=Configuration(), taxonomy=Taxonomy()):
        self.configuration, self.taxonomy = configuration, taxonomy
        self.states, self.counts, self.used_tasks, self.used_groups = {}, {}, set(), set()
        self._direct = DirectEvidenceGate(configuration.max_events)
        self.policy_counts = {}

    def register_taxonomy(self, taxonomy):
        if not isinstance(taxonomy, Taxonomy): raise ValueError("TYPED_TAXONOMY_REQUIRED")
        self.taxonomy = taxonomy

    def register_task_mapping(self, task):
        if set(task.skill_ids)-{row[0] for row in self.taxonomy.skills}: raise ValueError("UNKNOWN_SKILL")
        return {"task_id": task.task_id, "mapping_version": task.mapping_version, "status": "validated"}

    def observe(self, evidence, reasons=None):
        if reasons is None:
            plan = self._direct.append(evidence)
            if plan is None: return
            self.states, self.counts, self.used_tasks, self.used_groups = {}, {}, set(), set()
            self.policy_counts = {}
            for row in plan:
                if "SUPERSEDED_BY_CORRECTION" not in row["reasons"]: self.observe(row["evidence"], row["reasons"])
            return
        reasons = tuple(dict.fromkeys(tuple(reasons)+tuple(local_reasons(evidence))))
        if evidence.task.split == "protected_test" or "RESTRICTED_ANCESTRY_OR_CONTENT" in reasons: return
        for skill in evidence.task.skill_ids:
            key = evidence.scope.key+":"+skill
            counts = self.counts.setdefault(key, {"raw_attempts": 0, "effective_observations": 0, "accepted": 0, "failed": 0, "unavailable": 0})
            counts["raw_attempts"] += 1
            if reasons:
                counts["unavailable"] += 1
                continue
            counts["effective_observations"] += 1
            counts["accepted" if evidence.value == 1 else "failed"] += 1
            self.used_tasks.add(evidence.scope.key+":"+evidence.task.task_id)
            self.used_groups.add(evidence.scope.key+":"+evidence.task.group_id)
            for policy in self.configuration.policy_ids:
                if admissible(policy, evidence.task): continue
                state_id = state_key(evidence.scope, skill, policy)
                prior = self.states.get(state_id, initial(policy, self.configuration))
                self.states[state_id], _ = revision(prior, policy, evidence.task, evidence.value, self.configuration)
                if policy in {"beta_reference_v1", "grid_difficulty_v1"} or evidence.task.signal_probability > 0:
                    self.policy_counts[state_id] = self.policy_counts.get(state_id, 0)+1

    def get_distribution(self, scope, skill, policy):
        if policy not in self.configuration.policy_ids: raise ValueError("POLICY_NOT_ENABLED")
        return self.states.get(state_key(scope, skill, policy), initial(policy, self.configuration))

    def assess(self, scope, targets=None):
        if scope.metric_id != "correctness": raise ValueError("UNSUPPORTED_CAPABILITY_METRIC")
        targets = targets or {}
        if set(targets)-{row[0] for row in self.taxonomy.skills}: raise ValueError("UNKNOWN_TARGET_SKILL")
        rows = []
        for skill, _, description in self.taxonomy.skills:
            target = targets.get(skill)
            if target is not None: finite(target, 0, 1)
            counts = self.counts.get(scope.key+":"+skill, {"raw_attempts": 0, "effective_observations": 0, "accepted": 0, "failed": 0, "unavailable": 0})
            n, success = counts["effective_observations"], counts["accepted"]
            interval = wilson(success, n)
            raw = {"mean": success/n if n else None, "wilson_interval": interval, "point_gap": max(0.0, target-success/n) if n and target is not None else None,
                   "estimand": "observed channel success fraction; heterogeneous difficulty/noise is not normalized"}
            policies = []
            for policy in self.configuration.policy_ids:
                state = self.get_distribution(scope, skill, policy)
                summary = state.summary(target)
                prior_summary = initial(policy, self.configuration).summary(target)
                policy_n = self.policy_counts.get(state_key(scope, skill, policy), 0)
                if target is None or n == 0: status = "unassessed"
                elif policy_n == 0: status = "invalid_comparison" if policy == "beta_reference_v1" else "insufficient_evidence"
                elif policy_n < self.configuration.minimum_evidence or summary["credible_interval"][1]-summary["credible_interval"][0] > self.configuration.maximum_interval_width: status = "insufficient_evidence"
                elif summary["gap_probability"] >= self.configuration.decision_probability: status = "likely_below_target"
                elif 1-summary["gap_probability"] >= self.configuration.decision_probability: status = "likely_meeting_target"
                else: status = "inconclusive"
                policies.append({"policy": policy, "status": status, "effective_observations": policy_n, "posterior": summary, "prior": prior_summary})
            rows.append({"skill_id": skill, "description": description, "target": target, **counts, "raw_reference": raw, "policies": policies,
                         "internal_knowledge_gap": "unassessed" if n == 0 else "limited_evidence" if n < self.configuration.minimum_evidence else "assessed_with_uncertainty",
                         "candidate_data_gap": {"status": "hypothesis_requires_controlled_intervention", "cause_probabilities": None}})
        return {"schema_version": VERSION, "scope": asdict(scope), "taxonomy_version": self.taxonomy.version, "skills": rows,
                "limitations": ["Separate posterior views are not combined as independent evidence.", "Difficulty/reference targets are declared, not learned from one response.", "No mastery, neural cause or training benefit is established."]}

    def identify_gaps(self, profile):
        return [{"skill_id": row["skill_id"], "policies": row["policies"], "target": row["target"]} for row in profile["skills"]]

    def diagnose(self, evidence):
        claims = __import__("json").loads(evidence.complexity_claims_json)
        proven = any(c.get("status") == "proven" for c in claims)
        if evidence.outcome_status in {"infrastructure_error", "unavailable", "invalid_spec"}:
            names = ["evaluator_or_environment_unavailable"]
        elif evidence.outcome_status == "timeout":
            names = ["resource_mismatch_with_proof_evidence" if proven else "resource_mismatch_not_attributed", "algorithm_or_implementation_requires_assessment"]
        elif evidence.outcome_status == "wrong_answer": names = ["algorithm_implementation_or_boundary_ambiguity", "efficiency_not_assessed_for_incorrect_program"]
        elif evidence.outcome_status == "compile_error": names = ["compilation_or_language_compatibility_issue"]
        else: names = ["insufficient_evidence_for_causal_diagnosis"]
        return [{"kind": name, "evidence_ids": [evidence.evidence_id], "status": "qualitative_hypothesis", "cause_probability": None,
                 "next_assessment": "Use a separately specified diagnostic task or verify evaluator/environment conditions.", "neural_layer_attribution": None} for name in names]

    def propose_assessment(self, scope, candidates, budget, policy="information_per_cost_v1", state_policy="grid_noise_v1", cost_unit="assessment", seed=0):
        finite(budget, 0, 1e6)
        if policy not in {"information_per_cost_v1", "random_v1", "largest_uncertainty_v1", "predictive_entropy_v1"}: raise ValueError("UNKNOWN_SELECTION_POLICY")
        if len(candidates) > 256: raise ValueError("CANDIDATE_POOL_TOO_LARGE")
        if len({task.task_id for task in candidates}) != len(candidates): raise ValueError("DUPLICATE_CANDIDATE_ID")
        if scope.metric_id != "correctness": raise ValueError("UNSUPPORTED_ASSESSMENT_METRIC")
        if state_policy == "grid_discount_v1": raise ValueError("DISCOUNTED_ASSESSMENT_LIKELIHOOD_UNSUPPORTED")
        scores, excluded = [], []
        for task in sorted(candidates, key=lambda t: t.task_id):
            reasons = []
            if set(task.skill_ids)-{row[0] for row in self.taxonomy.skills}: reasons.append("UNKNOWN_SKILL")
            if task.difficulty is not None and task.difficulty_anchor_id is None: reasons.append("DIFFICULTY_ANCHOR_MISSING")
            if not task.approved or task.split not in {"development", "synthetic"}: reasons.append("UNAPPROVED_OR_NON_DEVELOPMENT")
            if len(task.skill_ids) != 1 or task.mapping_source == "inferred": reasons.append("MAPPING_UNSUPPORTED")
            if task.reference_distribution_id != scope.reference_distribution_id or task.difficulty is not None and task.difficulty_anchor_id != scope.difficulty_anchor_id: reasons.append("INCOMPATIBLE_ASSESSMENT_CONTEXT")
            if task.cost is None or task.cost <= 0: reasons.append("UNKNOWN_OR_ZERO_COST")
            elif task.cost > budget: reasons.append("BUDGET_EXCEEDED")
            if task.cost_unit != cost_unit: reasons.append("COST_UNIT_MISMATCH")
            if scope.key+":"+task.task_id in self.used_tasks or scope.key+":"+task.group_id in self.used_groups: reasons.append("REPEAT_LIMIT")
            if budget == 0: reasons.append("ZERO_BUDGET")
            if reasons:
                excluded.append({"task_id": task.task_id, "reasons": reasons}); continue
            state = self.get_distribution(scope, task.skill_ids[0], state_policy)
            if not isinstance(state, Grid): raise ValueError("FINITE_GRID_REQUIRED_FOR_ASSESSMENT")
            information = state.information(task.difficulty or 0.0, task.signal_probability)
            value = information["expected_information_nats"]/task.cost
            if policy == "largest_uncertainty_v1": value = state.summary()["variance"]
            elif policy == "predictive_entropy_v1": value = information["predictive_entropy_nats"]
            scores.append({"task_id": task.task_id, "skill_id": task.skill_ids[0], "cost": task.cost, "cost_unit": cost_unit, "score": value,
                           "score_unit": "nats/"+cost_unit if policy == "information_per_cost_v1" else "variance" if policy == "largest_uncertainty_v1" else "nat", **information})
        scores.sort(key=lambda x: (-x["score"], x["task_id"]))
        chosen = random.Random(seed).choice(sorted(scores, key=lambda x: x["task_id"])) if policy == "random_v1" and scores else scores[0] if scores else None
        if policy == "information_per_cost_v1" and chosen and chosen["expected_information_nats"] <= 1e-12: chosen = None
        return {"schema_version": VERSION, "policy": policy, "state_policy": state_policy, "scope": asdict(scope), "status": "proposed" if chosen else "no_action",
                "chosen": chosen, "candidates": scores, "excluded": excluded, "budget": budget, "cost_unit": cost_unit,
                "execution": "proposal_only_no_external_action"}

    def serialize(self):
        return {"states": {k: state_payload(v) for k, v in sorted(self.states.items())}, "counts": self.counts, "policy_counts": self.policy_counts,
                "used_tasks": sorted(self.used_tasks), "used_groups": sorted(self.used_groups)}

    def restore(self, data):
        self.states = {k: restore_state(v) for k, v in data["states"].items()}; self.counts = data["counts"]
        self.policy_counts = data.get("policy_counts", {})
        self.used_tasks, self.used_groups = set(data["used_tasks"]), set(data["used_groups"])
