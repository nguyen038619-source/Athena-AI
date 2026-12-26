"""athena-judge command line. JSON stdout contains one object, logs go to stderr."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import platform
import shutil
import sys
from .contracts import AnalysisRequest, Policy, SourceUnit
from .orchestration import analyze
from .judging import ProblemSpec, judge
from .benchmarking import benchmark
from .languages.cpp import flags_from_database
from .reporting import exit_code, redact, render, validate, validate_report


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("INVALID_ARGUMENTS")


def load_json(path, max_bytes=1048576):
    p = Path(path)
    if any(name == ".env" or name.startswith(".env.") for name in (p.name, p.resolve().name)):
        raise ValueError("ENVIRONMENT_FILE_REFUSED")
    if not p.is_file():
        raise ValueError("JSON_INPUT_NOT_FILE")
    with p.open("rb") as stream:
        raw = stream.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError("JSON_INPUT_TOO_LARGE")
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError("DUPLICATE_JSON_KEY")
            result[k] = v
        return result
    def nonfinite(value):
        raise ValueError("NONFINITE_JSON_NUMBER")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=nonfinite)


def doctor():
    return {"schema_version": "1.0.0", "tool": "athena-judge", "version": "0.1.0",
        "python": platform.python_version(), "platform": platform.system(),
        "capabilities": {"python_static": True, "cpp_trusted_static": bool(shutil.which("clang++")),
            "cpp_untrusted_static": False, "isolated_judge": False, "benchmark": False,
            "clang_tidy_integration": False, "ruff_integration": False},
        "reason_codes": ["ISOLATION_UNAVAILABLE", "NO_RUNNER_ADAPTER_CONFIGURED"],
        "note": "No dynamic host fallback. Trusted C++ parsing requires --trusted-source; no headers or plugins."}


def parser():
    p = Parser(prog="athena-judge")
    p.add_argument("--version", action="version", version="athena-judge 0.1.0")
    sub = p.add_subparsers(dest="command", required=True, parser_class=Parser)
    for name in ("analyze", "test", "benchmark"):
        command = sub.add_parser(name)
        command.add_argument("file")
        command.add_argument("--format", choices=("json", "text"), default="text")
        command.add_argument("--dimensions", default="n,m,V,E,k")
        command.add_argument("--trusted-source", action="store_true", help="Allow host Clang parsing ONLY of operator-reviewed C++ source; not a sandbox")
        command.add_argument("--compilation-database")
        command.add_argument("--hardware-snapshot", help="Optional validated hardware_palace inventory JSON")
        command.add_argument("--hardware-telemetry", help="Optional separately collected hardware telemetry JSON")
        command.add_argument("--hardware-characterization", help="Optional explicitly collected characterization JSON")
        if name != "analyze":
            command.add_argument("--problem", required=True)
            command.add_argument("--authorize-execution", action="store_true")
        if name == "benchmark":
            command.add_argument("--repetitions", type=int, default=3)
            command.add_argument("--warmups", type=int, default=1)
            command.add_argument("--max-budget-seconds", type=float, default=30)
    d = sub.add_parser("doctor")
    d.add_argument("--format", choices=("json", "text"), default="text")
    d.add_argument("--require", choices=("python_static", "cpp_trusted_static", "isolated_judge", "benchmark"))
    r = sub.add_parser("report")
    r.add_argument("file")
    r.add_argument("--format", choices=("json", "text"), default="text")
    return p


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    json_mode = any(arguments[i:i+2] == ["--format", "json"] for i in range(len(arguments)))
    try:
        args = parser().parse_args(arguments)
        json_mode = args.format == "json"
        if args.command == "doctor":
            result = doctor()
            print(json.dumps(result, sort_keys=True, indent=2) if json_mode else "\n".join(f"{k}: {'available' if v else 'unavailable'}" for k, v in result["capabilities"].items()) + "\n" + result["note"])
            return 4 if args.require and not result["capabilities"][args.require] else 0
        if args.command == "report":
            report = validate_report(redact(load_json(args.file, 8388608)))
            print(render(report, args.format))
            return exit_code(report)
        source = SourceUnit.from_path(args.file)
        flags = flags_from_database(args.compilation_database, source.path) if args.compilation_database else ("-std=c++20",)
        policy = Policy(id="trusted-cpp-static-v1" if args.trusted_source else "static-v1", trusted_cpp=args.trusted_source, compile_flags=flags)
        request = AnalysisRequest(source, policy, dimensions=tuple(args.dimensions.split(",")))
        # Validate fixtures before invoking even a trusted compiler.
        problem = None
        if args.command != "analyze":
            value = load_json(args.problem)
            schema = json.loads((Path(__file__).parent / "schemas/problem.schema.json").read_text())
            validate(value, schema)
            problem = ProblemSpec.from_dict(value)
            if source.language != problem.language:
                raise ValueError("PROBLEM_LANGUAGE_MISMATCH")
        report = analyze(request)
        if args.command == "test":
            report = judge(source, problem, report, authorized=args.authorize_execution)
        elif args.command == "benchmark":
            report = benchmark(source, problem, report, authorized=args.authorize_execution,
                repetitions=args.repetitions, warmups=args.warmups, max_budget_seconds=args.max_budget_seconds)
        if (args.hardware_telemetry or args.hardware_characterization) and not args.hardware_snapshot:
            raise ValueError("HARDWARE_SNAPSHOT_REQUIRED")
        if args.hardware_snapshot:
            try:
                from hardware_palace import HardwareSnapshot, Measurements, CodeJudgeHardwareContext, attach_to_report
            except ImportError:
                raise ValueError("HARDWARE_BRIDGE_UNAVAILABLE")
            context = CodeJudgeHardwareContext(HardwareSnapshot.from_path(args.hardware_snapshot),
                Measurements.from_path(args.hardware_telemetry) if args.hardware_telemetry else None,
                Measurements.from_path(args.hardware_characterization) if args.hardware_characterization else None)
            report = attach_to_report(report, context)
        print(render(report, args.format))
        return exit_code(report)
    except KeyboardInterrupt:
        error, code = "CANCELLED", 4
    except (ValueError, SyntaxError, UnicodeError, LookupError, RecursionError) as exception:
        error = str(exception) if str(exception).isupper() and len(str(exception)) < 128 else "INVALID_REQUEST"
        code = 4 if error in {"UNSUPPORTED_LANGUAGE", "HARDWARE_BRIDGE_UNAVAILABLE"} else 2
    except OSError:
        error, code = "FILE_OR_TOOL_IO_ERROR", 3
    if json_mode:
        print(json.dumps({"schema_version": "1.0.0", "error": {"code": error}}))
    else:
        print("athena-judge: " + error, file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
