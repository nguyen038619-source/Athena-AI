"""Independent, immutable JSON-contract bridge to the native hardware collector."""
from .contracts import (HardwareSnapshot, Measurements, HardwareSnapshotProvider, TelemetryProvider,
                        CharacterizationProvider, ResourceGraphQuery, NativeProvider)
from .codejudge import CodeJudgeHardwareContext, attach_to_report

__all__ = ["HardwareSnapshot", "Measurements", "HardwareSnapshotProvider", "TelemetryProvider",
           "CharacterizationProvider", "ResourceGraphQuery", "NativeProvider", "CodeJudgeHardwareContext", "attach_to_report"]
