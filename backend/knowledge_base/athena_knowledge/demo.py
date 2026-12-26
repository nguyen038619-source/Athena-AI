"""A real statistical feedback loop driven by labeled synthetic outcomes, not a coding model."""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from .contracts import Evidence, Scope, Task, Taxonomy, VERSION, canonical, digest
from .runtime import KnowledgeRuntime


def demo(output):
    output = Path(output); output.mkdir(parents=True, exist_ok=False)
    base = datetime(2000, 1, 1, tzinfo=timezone.utc)
    stamp = lambda seconds: (base+timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")
    clock = [stamp(0)]
    scope = Scope("synthetic-demo-student", "fixture-v0", "no-model-tools", "synthetic-judge-v1", "reference-b0-v1")
    trace = []
    with KnowledgeRuntime(output/"ledger.sqlite3", clock=lambda: clock[0]) as runtime:
        runtime.register_taxonomy(Taxonomy())
        skills = ("algorithms.graph.traversal", "algorithms.sorting", "algorithms.binary_search")
        streams = ((1, 1, 1, 0, 0), (1, 1, 1, 1, 1), (0, 0, 1, 0, 1))
        for index in range(15):
            k, i = index//5, index%5
            task = Task(f"demo-task-{index}", (skills[k],), f"demo-group-{index}", mapping_source="synthetic")
            runtime.register_task_mapping(task)
            clock[0] = stamp(index*10)
            expectation = runtime.predict(scope, task, f"attempt-{index}")
            y = streams[k][i]
            evidence = Evidence(f"demo-event-{index}", scope, task, f"attempt-{index}", y, "accepted" if y else "wrong_answer",
                stamp(index*10+1), stamp(index*10+2), training_export_eligible=True, license_status="permitted", content_hash=digest(["synthetic-observation", index, y]))
            runtime.ingest(evidence)
            trace.append({"evidence_id": evidence.evidence_id, "expectation_id": expectation["expectation_id"], "revision": runtime.get_impression(evidence.evidence_id)})
        noise = Task("a-noisy-assessment", (skills[0],), "future-noise", mapping_source="synthetic", signal_probability=0)
        signal = Task("b-informative-assessment", (skills[0],), "future-signal", mapping_source="synthetic", signal_probability=1)
        for task in (noise, signal): runtime.register_task_mapping(task)
        proposal = runtime.propose_assessment(scope, [noise, signal], 1)
        profile = runtime.profile(scope, {skill: .8 for skill in skills})
        result = {"schema_version": VERSION, "mode": "synthetic", "model_present": False, "neural_training": False,
            "scope": asdict(scope), "trace": trace, "profile": profile, "proposal": proposal,
            "replay": {k: v for k, v in runtime.replay().items() if k != "state"}, "eligible_export": runtime.export()}
        (output/"demo.json").write_text(json.dumps(result, indent=2)+"\n")
        (output/"scope.json").write_text(json.dumps(asdict(scope), indent=2)+"\n")
        (output/"targets.json").write_text(json.dumps({skill: .8 for skill in skills}, indent=2)+"\n")
    return {"schema_version": VERSION, "mode": "synthetic", "status": "completed", "observations": len(trace),
            "replay_matches": result["replay"]["matches_persisted"], "next_assessment": proposal["chosen"]["task_id"],
            "neural_training": False}
