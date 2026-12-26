"""JSON-only local CLI. No networking or autonomous external actions."""
import argparse
from dataclasses import asdict
import json
import signal
import sys
from .contracts import Configuration, Evidence, Scope, Task, Taxonomy, VERSION, read_json
from .runtime import KnowledgeRuntime
from .mathematics import NumericalFailure


class Parser(argparse.ArgumentParser):
    def error(self, message): raise ValueError("INVALID_ARGUMENTS")


def parser():
    p = Parser(prog="athena-knowledge")
    p.add_argument("--state", help="Explicit local SQLite ledger path")
    p.add_argument("--version", action="version", version="athena-knowledge 1.0.0")
    sub = p.add_subparsers(dest="command", required=True, parser_class=Parser)
    sub.add_parser("engines")
    v = sub.add_parser("validate"); v.add_argument("file")
    for name in ("taxonomy-register", "task-register", "ingest", "intervention-record"):
        child = sub.add_parser(name); child.add_argument("file")
    pred = sub.add_parser("predict"); pred.add_argument("--scope", required=True); pred.add_argument("--task", required=True); pred.add_argument("--attempt", required=True)
    imp = sub.add_parser("impression"); imp.add_argument("evidence_id"); imp.add_argument("--audit", action="store_true")
    profile = sub.add_parser("profile"); profile.add_argument("--scope", required=True); profile.add_argument("--targets")
    for name in ("state", "history"):
        child = sub.add_parser(name); child.add_argument("--scope", required=True); child.add_argument("--skill", required=True)
        if name == "state": child.add_argument("--policy", default="beta_reference_v1")
    prop = sub.add_parser("propose"); prop.add_argument("--scope", required=True); prop.add_argument("--candidates", required=True); prop.add_argument("--budget", type=float, required=True)
    prop.add_argument("--policy", default="information_per_cost_v1"); prop.add_argument("--seed", type=int, default=0)
    prop.add_argument("--cost-unit", default="assessment")
    sub.add_parser("replay")
    exp = sub.add_parser("export"); exp.add_argument("--kind", choices=("training-candidates", "scientific"), default="training-candidates")
    d = sub.add_parser("demo"); d.add_argument("--output", required=True)
    sim = sub.add_parser("simulate"); sim.add_argument("--manifest", required=True); sim.add_argument("--output", required=True); sim.add_argument("--budget-seconds", type=float, default=180)
    return p


def execute(args):
    if args.command == "engines":
        return {"schema_version": VERSION, "impression_policies": list(Configuration().policy_ids), "optional_experimental_policies": ["grid_difficulty_v1", "grid_discount_v1"],
            "skill_gap": ["raw_wilson_v1", "beta_reference_v1", "grid_noise_v1"], "assessment": ["random_v1", "largest_uncertainty_v1", "information_per_cost_v1"],
            "requires_model": False, "requires_network": False, "neural_training": "unsupported"}, 0
    if args.command == "validate":
        value = Evidence.from_dict(read_json(args.file)); return {"schema_version": VERSION, "status": "valid", "evidence_id": value.evidence_id}, 0
    if args.command == "demo":
        from .demo import demo
        return demo(args.output), 0
    if args.command == "simulate":
        from .simulation import run_experiments
        # The handler only sets a flag; completed raw runs remain saved if cancelled.
        cancelled = [False]
        old = signal.signal(signal.SIGINT, lambda *_: cancelled.__setitem__(0, True))
        try: result = run_experiments(read_json(args.manifest), args.output, max_seconds=args.budget_seconds, cancel=lambda: cancelled[0])
        finally: signal.signal(signal.SIGINT, old)
        return {key: value for key, value in result.items() if key not in {"summary", "paired_comparisons"}}, 0 if result["status"] == "completed" and not result["failed_runs"] else 5 if result["failed_runs"] else 4 if result["stop_reason"] == "CANCELLED" else 6
    if not args.state: raise ValueError("EXPLICIT_STATE_PATH_REQUIRED")
    with KnowledgeRuntime(args.state) as runtime:
        command = args.command
        if command == "taxonomy-register":
            data = read_json(args.file)
            result = runtime.register_taxonomy(Taxonomy(data["version"], tuple(tuple(r) for r in data["skills"]), tuple(tuple(r) for r in data.get("prerequisites", []))))
        elif command == "task-register": result = runtime.register_task_mapping(Task.from_dict(read_json(args.file)))
        elif command == "ingest": result = runtime.ingest(Evidence.from_dict(read_json(args.file)))
        elif command == "intervention-record": result = runtime.record_intervention_outcome(read_json(args.file))
        elif command == "predict": result = runtime.predict(Scope.from_dict(read_json(args.scope)), Task.from_dict(read_json(args.task)), args.attempt)
        elif command == "impression": result = runtime.get_impression(args.evidence_id, args.audit)
        elif command == "profile": result = runtime.profile(Scope.from_dict(read_json(args.scope)), read_json(args.targets) if args.targets else None)
        elif command == "state": result = runtime.get_state(Scope.from_dict(read_json(args.scope)), args.skill, args.policy)
        elif command == "history": result = {"schema_version": VERSION, "history": runtime.get_history(Scope.from_dict(read_json(args.scope)), args.skill)}
        elif command == "propose": result = runtime.propose_assessment(Scope.from_dict(read_json(args.scope)), [Task.from_dict(row) for row in read_json(args.candidates)], args.budget, policy=args.policy, seed=args.seed, cost_unit=args.cost_unit)
        elif command == "replay": result = {key: value for key, value in runtime.replay().items() if key != "state"}
        elif command == "export": result = runtime.scientific_report() if args.kind == "scientific" else runtime.export()
        else: raise ValueError("UNKNOWN_COMMAND")
    return result, 0


def main(argv=None):
    try:
        result, code = execute(parser().parse_args(argv))
        print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False)); return code
    except KeyboardInterrupt:
        error, code = "CANCELLED", 4
    except FileExistsError:
        error, code = "OUTPUT_EXISTS_HISTORY_PRESERVED", 2
    except NumericalFailure:
        error, code = "NUMERICAL_FAILURE", 5
    except (ValueError, KeyError, TypeError, ArithmeticError) as exception:
        error = str(exception) if str(exception).isupper() and len(str(exception)) < 128 else "INVALID_INPUT"
        code = 6 if "BUDGET" in error else 4 if any(part in error for part in ("UNAVAILABLE", "UNSUPPORTED", "NOT_REGISTERED")) else 2
    except OSError:
        error, code = "LOCAL_IO_ERROR", 3
    except __import__("sqlite3").Error:
        error, code = "PERSISTENCE_ERROR", 3
    print(json.dumps({"schema_version": VERSION, "status": "error", "error": {"code": error}}))
    return code


if __name__ == "__main__": raise SystemExit(main())
