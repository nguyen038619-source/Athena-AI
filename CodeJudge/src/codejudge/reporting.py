"""Schema validation and presentation; depends only on contracts and the standard library."""
import json
from pathlib import Path
import re
from .contracts import EvaluationReport


def validate(value, schema, root=None):
    """Validate this package's documented JSON Schema subset without runtime dependencies."""
    root = schema if root is None else root
    if "$ref" in schema:
        reference = root
        for part in schema["$ref"].removeprefix("#/").split("/"):
            reference = reference[part]
        return validate(value, reference, root)
    if "anyOf" in schema:
        for item in schema["anyOf"]:
            try:
                validate(value, item, root)
                return
            except ValueError:
                pass
        raise ValueError("SCHEMA_UNION_MISMATCH")
    kinds = {"object": lambda x: isinstance(x, dict), "array": lambda x: isinstance(x, (list, tuple)),
        "string": lambda x: isinstance(x, str), "integer": lambda x: type(x) is int,
        "number": lambda x: type(x) in {int, float} and __import__("math").isfinite(x), "boolean": lambda x: type(x) is bool, "null": lambda x: x is None}
    kind = schema.get("type")
    if kind and not kinds[kind](value):
        raise ValueError("SCHEMA_TYPE_MISMATCH")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError("SCHEMA_ENUM_MISMATCH")
    if isinstance(value, dict):
        if set(schema.get("required", ())) - set(value):
            raise ValueError("SCHEMA_REQUIRED_FIELD")
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False and set(value) - set(properties):
            raise ValueError("SCHEMA_UNKNOWN_FIELD")
        for key, child in value.items():
            if key in properties:
                validate(child, properties[key], root)
    if isinstance(value, (list, tuple)):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", float("inf")):
            raise ValueError("SCHEMA_ARRAY_LENGTH")
        for item in value:
            if "items" in schema:
                validate(item, schema["items"], root)
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", float("inf")):
            raise ValueError("SCHEMA_STRING_LENGTH")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            raise ValueError("SCHEMA_PATTERN_MISMATCH")
    if type(value) in {int, float}:
        if value < schema.get("minimum", -float("inf")) or value > schema.get("maximum", float("inf")):
            raise ValueError("SCHEMA_NUMBER_RANGE")


def validate_report(value):
    schema = json.loads((Path(__file__).parent / "schemas" / "report.schema.json").read_text())
    validate(value, schema)
    # Source ranges are end-exclusive and ordered.
    for finding in value["findings"]:
        r = finding["range"]
        if (r["end_line"], r["end_column"]) < (r["start_line"], r["start_column"]):
            raise ValueError("SCHEMA_RANGE_ORDER")
    for metric in value["performance"]:
        if metric["status"] == "unavailable" and (metric["value"] is not None or not metric["reason"]):
            raise ValueError("UNAVAILABLE_METRIC_REQUIRES_NULL_AND_REASON")
        if metric["status"] != "unavailable" and metric["value"] is None:
            raise ValueError("AVAILABLE_METRIC_REQUIRES_VALUE")
    for claim in value["complexity_claims"]:
        if claim["status"] == "unknown" and claim["expression"] != "unknown":
            raise ValueError("UNKNOWN_CLAIM_REQUIRES_UNKNOWN_EXPRESSION")
    return value


def redact(value):
    if isinstance(value, str):
        value = re.sub(r"(?i)\b(?:sk-[A-Za-z0-9_-]{12,}|(?:api[_-]?key|password|secret|token)\s*[:=]\s*[^\s,;]+)", "[REDACTED]", value)
        return re.sub(r"(?<![\w:])(?:[A-Za-z]:\\|/)(?:[^\s\"'<>]+[/\\])[^\s\"'<>]*", "[PRIVATE_PATH]", value)
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    return value


def report_dict(report):
    return validate_report(redact(report.to_dict()))


def render(report, format="text"):
    data = report_dict(report) if isinstance(report, EvaluationReport) else validate_report(report)
    if format == "json":
        return json.dumps(data, sort_keys=True, indent=2, allow_nan=False)
    lines = ["CodeJudge " + data["status"] + " (" + data["language"] + ", policy " + data["policy_id"] + ")"]
    for f in data["findings"]:
        r = f["range"]
        lines.append(f"{r['start_line']+1}:{r['start_column']+1} {f['severity']} {f['rule_id']}: {f['message']}")
    for c in data["complexity_claims"]:
        lines.append(f"{c['scope']} {c['resource']} [{c['case']}]: {c['expression']} ({c['status']})")
        lines.extend("  Assumption: " + a for a in c["assumptions"])
        lines.extend("  Unsupported: " + a for a in c["unsupported_constructs"])
    for t in data["test_results"]:
        lines.append(t["id"] + ": " + t["run"]["verdict"] + (" (" + t["run"]["reason"] + ")" if t["run"]["reason"] else ""))
    for m in data["performance"]:
        lines.append(m["name"] + ": " + (str(m["value"]) + " " + m["unit"] if m["value"] is not None else "unavailable (" + str(m["reason"]) + ")"))
    lines.extend("Limitation: " + s for s in data["limitations"])
    return "\n".join(lines)


def exit_code(report):
    status = report.status if isinstance(report, EvaluationReport) else report["status"]
    return {"completed": 0, "failed": 1, "invalid_request": 2, "infrastructure_error": 3, "inconclusive": 4}[status]
