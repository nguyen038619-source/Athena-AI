"""Validator for the JSON Schema vocabulary used by the knowledge contracts, not a general implementation."""
import math
import re


def validate(value, schema, root=None):
    root = schema if root is None else root
    if "$ref" in schema:
        target = root
        for name in schema["$ref"].removeprefix("#/").split("/"):
            target = target[name]
        return validate(value, target, root)
    for branch in schema.get("allOf", ()):
        validate(value, branch, root)
    if "anyOf" in schema:
        if not any(matches(value, branch, root) for branch in schema["anyOf"]):
            raise ValueError("SCHEMA_ANY_OF")
    if "not" in schema and matches(value, schema["not"], root):
        raise ValueError("SCHEMA_NOT")
    if "if" in schema:
        validate(value, schema.get("then" if matches(value, schema["if"], root) else "else", {}), root)
    kinds = {"object": lambda x: isinstance(x, dict), "array": lambda x: isinstance(x, list),
             "string": lambda x: isinstance(x, str), "null": lambda x: x is None,
             "boolean": lambda x: type(x) is bool, "integer": lambda x: type(x) is int,
             "number": lambda x: type(x) in {int, float} and math.isfinite(x)}
    types = schema.get("type", [])
    if isinstance(types, str):
        types = [types]
    if types and not any(kinds[t](value) for t in types):
        raise ValueError("SCHEMA_TYPE")
    if "const" in schema and (type(value) != type(schema["const"]) or value != schema["const"]):
        raise ValueError("SCHEMA_CONST")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError("SCHEMA_ENUM")
    if isinstance(value, dict):
        if set(schema.get("required", ())) - set(value):
            raise ValueError("SCHEMA_REQUIRED")
        properties = schema.get("properties", {})
        additional = schema.get("additionalProperties", True)
        for key, child in value.items():
            if key in properties:
                validate(child, properties[key], root)
            elif additional is False:
                raise ValueError("SCHEMA_UNKNOWN_FIELD")
            elif isinstance(additional, dict):
                validate(child, additional, root)
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", float("inf")):
            raise ValueError("SCHEMA_ARRAY_SIZE")
        if schema.get("uniqueItems") and any(item in value[:i] for i, item in enumerate(value)):
            raise ValueError("SCHEMA_DUPLICATE_ARRAY_ITEM")
        for child in value:
            if "items" in schema:
                validate(child, schema["items"], root)
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", float("inf")) or "pattern" in schema and not re.search(schema["pattern"], value):
            raise ValueError("SCHEMA_STRING")
    if type(value) in {int, float} and (not math.isfinite(value) or value < schema.get("minimum", -float("inf")) or value > schema.get("maximum", float("inf"))):
        raise ValueError("SCHEMA_NUMBER")
    if type(value) in {int, float} and "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
        raise ValueError("SCHEMA_EXCLUSIVE_MINIMUM")


def matches(value, schema, root):
    try:
        validate(value, schema, root)
        return True
    except ValueError:
        return False
