"""A small JSON Schema check for tool arguments (WS25 task 1).

Only the keywords the tool input schemas of ``hub.mcp.tools`` use:
``type`` (object, string, integer, number, boolean, array, null, or a list
of them), ``properties``, ``required``, ``additionalProperties: false``,
``enum``, ``items``, ``minItems``, ``maxItems``, ``minimum``, ``maximum``,
``minLength`` and ``maxLength``. A full validator would be a new dependency
(contributor rule 3.6) for a fixed set of schemas this module is tested
against.
"""
from __future__ import annotations

from collections.abc import Mapping

_TYPES = {
    "object": lambda v: isinstance(v, Mapping),
    "string": lambda v: isinstance(v, str),
    # JSON true is not a number.
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "array": lambda v: isinstance(v, list),
    "null": lambda v: v is None,
}


def problems(value: object, schema: Mapping, where: str = "arguments") -> list[str]:
    """Every way *value* breaks *schema* (empty when it fits)."""
    kinds = schema.get("type")
    if kinds is not None:
        names = kinds if isinstance(kinds, list) else [kinds]
        if not any(_TYPES[name](value) for name in names):
            return [f"{where}: must be {' or '.join(names)}"]
    found: list[str] = []
    if "enum" in schema and value not in schema["enum"]:
        found.append(f"{where}: must be one of {', '.join(map(str, schema['enum']))}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            found.append(f"{where}: too short")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            found.append(f"{where}: at most {schema['maxLength']} characters")
    if _TYPES["number"](value):
        if "minimum" in schema and value < schema["minimum"]:
            found.append(f"{where}: at least {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            found.append(f"{where}: at most {schema['maximum']}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            found.append(f"{where}: at least {schema['minItems']} item(s)")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            found.append(f"{where}: at most {schema['maxItems']} items")
        items = schema.get("items")
        if items:
            for i, item in enumerate(value):
                found += problems(item, items, f"{where}[{i}]")
    if isinstance(value, Mapping):
        props = schema.get("properties", {})
        for name in schema.get("required", []):
            if name not in value:
                found.append(f"{where}.{name}: required")
        for name, item in value.items():
            if name in props:
                found += problems(item, props[name], f"{where}.{name}")
            # Unknown fields are refused: a typo would otherwise be ignored silently.
            elif schema.get("additionalProperties") is False:
                found.append(f"{where}.{name}: unknown field")
    return found
