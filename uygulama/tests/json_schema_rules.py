"""Rules of OpenAI Structured Outputs (strict mode), as checkable test helpers.

Strict mode requires: an object at the root; ``additionalProperties: false`` on every
object; every property listed in ``required`` (optional values are ``anyOf [type, null]``);
at most 100 object properties in total and five levels of nesting; no recursion; only a
small subset of JSON Schema keywords. Used for every schema the application sends to the
model (``CV`` in S1-2, ``CVExtraction`` in S1-3).
"""

import json
from typing import Any

from pydantic import BaseModel

from tests.openai_mocks import ScriptedTransport, completed_response, make_provider

MAX_PROPERTIES = 100
MAX_NESTING = 5
EXPECTED_MODELS = {
    "Certification",
    "ContactInfo",
    "Education",
    "Language",
    "LeadershipRole",
    "Project",
    "Reference",
    "SkillCategory",
    "SkillSet",
    "WorkExperience",
}
FORBIDDEN_KEYWORDS = {
    "allOf",
    "oneOf",
    "not",
    "if",
    "then",
    "else",
    "patternProperties",
    "$dynamicRef",
    "$dynamicAnchor",
    "discriminator",
    "const",
    "format",
    "pattern",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "uniqueItems",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
}
# Types supported by strict mode (enums and anyOf are handled separately).
ALLOWED_TYPES = {"object", "array", "string", "number", "integer", "boolean", "null"}


# --- helpers ------------------------------------------------------------------------


def schema_nodes(schema: dict[str, Any]) -> list[dict[str, Any]]:
    """Every schema node (not property names) in the document, including ``$defs``."""
    nodes: list[dict[str, Any]] = []

    def visit(node: dict[str, Any]) -> None:
        nodes.append(node)
        for child in node.get("properties", {}).values():
            visit(child)
        if isinstance(node.get("items"), dict):
            visit(node["items"])
        for branch in node.get("anyOf", []):
            visit(branch)
        for definition in node.get("$defs", {}).values():
            visit(definition)

    visit(schema)
    return nodes


def resolve(node: dict[str, Any], defs: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in node:
        target = defs[node["$ref"].split("/")[-1]]
        node = {**target, **{key: value for key, value in node.items() if key != "$ref"}}
    return node


def measure(schema: dict[str, Any]) -> tuple[int, int]:
    """(total object properties with references expanded, deepest object nesting level)."""
    defs = schema.get("$defs", {})
    totals = {"properties": 0, "depth": 0}

    def visit(node: dict[str, Any], level: int, stack: tuple[str, ...]) -> None:
        if "$ref" in node:
            name = node["$ref"].split("/")[-1]
            assert name not in stack, f"recursive schema through {name}"
            stack = (*stack, name)
        node = resolve(node, defs)
        if "properties" in node:
            totals["properties"] += len(node["properties"])
            totals["depth"] = max(totals["depth"], level)
            for child in node["properties"].values():
                visit(child, level + 1, stack)
        if isinstance(node.get("items"), dict):
            visit(node["items"], level, stack)
        for branch in node.get("anyOf", []):
            visit(branch, level, stack)

    visit({key: value for key, value in schema.items() if key != "$defs"}, 1, ())
    return totals["properties"], totals["depth"]


def assert_openai_strict_compatible(schema: dict[str, Any], *, request_schema: bool) -> None:
    """Fail with a precise message if ``schema`` would be rejected in strict mode."""
    assert schema["type"] == "object", "the root must be an object"
    allowed_keywords = {
        "type",
        "properties",
        "required",
        "additionalProperties",
        "items",
        "anyOf",
        "description",
        "title",
        "$ref",
        "$defs",
    }
    if not request_schema:
        allowed_keywords.add("default")  # Pydantic adds defaults; the SDK strips them

    for node in schema_nodes(schema):
        assert not set(node) & FORBIDDEN_KEYWORDS, set(node) & FORBIDDEN_KEYWORDS
        assert set(node) <= allowed_keywords, f"unexpected keywords: {set(node) - allowed_keywords}"
        if "type" in node:
            assert node["type"] in ALLOWED_TYPES, node["type"]
        if node.get("type") == "object":
            assert node.get("additionalProperties") is False
            if request_schema:
                assert sorted(node.get("required", [])) == sorted(node["properties"])
        if "anyOf" in node:
            branches = node["anyOf"]
            assert len(branches) == 2, "anyOf may only express 'value or null'"
            assert {"type": "null"} in branches
        if node.get("type") == "array":
            assert isinstance(node.get("items"), dict)
        assert node != {}, "an empty schema (Any) is not allowed"

    properties, depth = measure(schema)
    assert properties <= MAX_PROPERTIES, f"{properties} properties"
    assert depth <= MAX_NESTING, f"nesting level {depth}"


async def captured_request_schema(
    schema_class: type[BaseModel], answer: dict[str, Any]
) -> dict[str, Any]:
    """The JSON schema the real SDK sends when the adapter parses into ``schema_class``.

    ``answer`` is the (valid) JSON the fake HTTP transport returns.
    """
    transport = ScriptedTransport(completed_response(json.dumps(answer)))
    provider, _ = make_provider(transport)
    await provider.generate_structured(system="sys", user="usr", schema=schema_class)
    text_format: dict[str, Any] = transport.body()["text"]["format"]
    assert text_format["type"] == "json_schema"
    assert text_format["strict"] is True
    schema: dict[str, Any] = text_format["schema"]
    return schema
