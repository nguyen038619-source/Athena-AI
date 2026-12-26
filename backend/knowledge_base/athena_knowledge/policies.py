"""Shared pure mathematical policies. Engines never access one another's private state."""
from dataclasses import asdict
from .contracts import digest
from .mathematics import Beta, Grid, discrete_kl


def initial(policy, config):
    return Beta(config.prior_alpha, config.prior_beta) if policy == "beta_reference_v1" else Grid.prior(config.grid_size, config.prior_alpha, config.prior_beta)


def admissible(policy, task):
    if policy == "beta_reference_v1" and (task.difficulty not in (None, 0) or task.signal_probability != 1):
        return "REFERENCE_REQUIRES_CLEAN_REFERENCE_TASK"
    if task.difficulty is not None and task.difficulty_anchor_id is None:
        return "DIFFICULTY_ANCHOR_MISSING"
    return None


def prediction(state, policy, task):
    if isinstance(state, Beta): return state.mean
    return state.predict(task.difficulty or 0.0, 1.0 if policy == "grid_difficulty_v1" else task.signal_probability)


def revision(state, policy, task, outcome, config):
    if isinstance(state, Beta):
        posterior = state.update(outcome)
        return posterior, posterior.kl_from(state)
    signal = 1.0 if policy == "grid_difficulty_v1" else task.signal_probability
    posterior = state.update(outcome, task.difficulty or 0.0, signal, config.discount if policy == "grid_discount_v1" else 1.0)
    return posterior, discrete_kl(posterior.log_masses, state.log_masses)


def state_payload(state):
    return asdict(state)


def restore_state(data):
    if "alpha" in data: return Beta(**data)
    return Grid(tuple(data["points"]), tuple(data["log_masses"]), tuple(data["base_log_masses"]))


def state_key(scope, skill, policy):
    return scope.key+":"+skill+":"+policy


def snapshot_id(state): return digest(state_payload(state))

