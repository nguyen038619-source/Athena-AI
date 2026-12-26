"""Execution boundary contract. No host subprocess fallback or custom sandbox."""
from dataclasses import dataclass
from typing import Protocol
from .contracts import RunResult

REQUIRED_GUARANTEES = frozenset({"network_disabled", "credentials_absent", "read_only_inputs", "disposable_storage",
    "cpu_limit", "memory_limit", "process_limit", "output_limit", "cleanup", "isolated_compilation"})


@dataclass(frozen=True)
class IsolationCapability:
    available: bool
    runner: str
    version: str | None
    guarantees: frozenset[str]
    reason: str | None = None


@dataclass(frozen=True)
class CapturedRun:
    result: RunResult
    stdout: bytes = b""


class IsolatedRunner(Protocol):
    def capability(self) -> IsolationCapability: ...
    def prepare(self, source, limits, *, cancel=None): ...
    def run(self, artifact, input_bytes, limits, *, cancel=None) -> CapturedRun: ...
    def cleanup(self, artifact): ...


class UnavailableRunner:
    def capability(self):
        return IsolationCapability(False, "none", None, frozenset(), "ISOLATION_UNAVAILABLE")


def isolation_reason(runner):
    capability = runner.capability()
    if not capability.available:
        return capability.reason or "ISOLATION_UNAVAILABLE"
    if not REQUIRED_GUARANTEES <= capability.guarantees:
        return "ISOLATION_POLICY_UNENFORCEABLE"
    return None
