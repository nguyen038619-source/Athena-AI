"""Actual bounded CPU measurements of pure numerical reduction and candidate scoring."""
from dataclasses import asdict
import json
from pathlib import Path
import platform
import statistics
import sys
import time
import tracemalloc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from athena_knowledge import Configuration, Scope, SkillGapEngine, Task
from athena_knowledge.mathematics import Grid

destination = Path(sys.argv[1])
if destination.exists(): raise SystemExit("Output exists; choose a new path to preserve research history")
measurements = []
for count in (100, 300, 1000):
    raw = []
    for repetition in range(3):
        state = Grid.prior(201)
        start = time.perf_counter()
        for i in range(count): state = state.update(int(i%3 != 0))
        raw.append(time.perf_counter()-start)
    measurements.append({"kind": "grid_updates", "events": count, "grid_size": 201, "raw_seconds": raw,
                         "median_seconds": statistics.median(raw), "state_bytes": len(json.dumps(asdict(state)).encode())})
scope = Scope("scaling-fixture", "v0", "none", "fixture", "reference-b0-v1")
for size in (8, 24, 64):
    engine = SkillGapEngine(Configuration(grid_size=201))
    candidates = [Task(f"candidate-{i}", ("algorithms.graph.traversal",), f"group-{i}", mapping_source="synthetic") for i in range(size)]
    raw = []
    for repetition in range(3):
        start = time.perf_counter(); engine.propose_assessment(scope, candidates, 1); raw.append(time.perf_counter()-start)
    measurements.append({"kind": "candidate_scoring", "candidates": size, "grid_size": 201, "raw_seconds": raw, "median_seconds": statistics.median(raw)})
tracemalloc.start()
states = [Grid.prior(201) for _ in range(16)]
current, peak = tracemalloc.get_traced_memory(); tracemalloc.stop()
result = {"schema_version": "1.0.0", "mode": "synthetic_cpu_workloads", "python": platform.python_version(), "os": platform.system(),
          "architecture": platform.machine(), "measurements": measurements, "sixteen_grid_states_traced_bytes": current,
          "sixteen_grid_states_peak_traced_bytes": peak, "limitations": ["Wall times include Python/math overhead and scheduling; no fixed performance target.",
              "tracemalloc covers Python allocations, not process RSS or native-library allocations.", "This measures the numerical engines, not a coding model or candidate program."]}
destination.parent.mkdir(parents=True,exist_ok=True)
destination.write_text(json.dumps(result,indent=2)+"\n")
print(json.dumps({"status":"completed","measurement_groups":len(measurements)}))
