"""The CV schema must be a clean, small JSON Schema that OpenAI Structured Outputs accepts.

Rules checked (OpenAI "strict" mode, see the README): the root is an object; every object
has ``additionalProperties: false``; every property is listed in ``required`` (optional
values are expressed as ``anyOf [type, null]``); at most 100 object properties in total and
five levels of nesting; no recursion; only a small subset of JSON Schema keywords.

Two schemas are checked: the one from ``CV.model_json_schema()`` and the one the real
OpenAI SDK actually sends when the adapter parses into ``CV`` (captured with the fake HTTP
transport from the S0-2 tests).
"""

import json
from typing import Any

import pytest

from app.schemas.cv import CV
from tests.cv_samples import complete_cv_payload
from tests.json_schema_rules import (
    EXPECTED_MODELS,
    assert_openai_strict_compatible,
    captured_request_schema,
    measure,
    schema_nodes,
)
from tests.openai_mocks import ScriptedTransport, completed_response, make_provider

# --- the schema exported by Pydantic ------------------------------------------------


def test_exported_schema_is_a_clean_object_schema() -> None:
    schema = CV.model_json_schema()

    assert schema["type"] == "object"
    assert set(schema["properties"]) == {
        "contact",
        "summary",
        "education",
        "work_experience",
        "skills",
        "projects",
        "certifications",
        "languages",
        "leadership_and_volunteering",
        "references",
    }
    assert set(schema["$defs"]) == EXPECTED_MODELS


def test_exported_schema_meets_the_openai_structured_output_rules() -> None:
    assert_openai_strict_compatible(CV.model_json_schema(), request_schema=False)


def test_schema_is_small_and_flat() -> None:
    properties, depth = measure(CV.model_json_schema())

    assert properties <= 70  # 100 is the OpenAI limit (60 before the S7-1 sections)
    assert depth <= 3


def test_schema_has_no_recursion() -> None:
    measure(CV.model_json_schema())  # raises AssertionError when a definition refers to itself


def test_every_model_forbids_additional_properties() -> None:
    schema = CV.model_json_schema()

    objects = [schema, *schema["$defs"].values()]
    assert all(node["additionalProperties"] is False for node in objects)


def test_exported_schema_has_no_auto_generated_field_titles() -> None:
    schema = CV.model_json_schema()

    for node in [schema, *schema["$defs"].values()]:
        assert all("title" not in prop for prop in node["properties"].values())


def test_schema_is_json_serializable_and_stable() -> None:
    first = json.dumps(CV.model_json_schema(), sort_keys=True)
    second = json.dumps(CV.model_json_schema(), sort_keys=True)

    assert first == second


def test_list_fields_are_arrays_of_simple_items_or_models() -> None:
    schema = CV.model_json_schema()
    work = schema["$defs"]["WorkExperience"]["properties"]["bullet_points"]
    skills = schema["$defs"]["SkillSet"]["properties"]["technical_skills"]
    sections = schema["properties"]["work_experience"]

    assert work["type"] == "array" and work["items"] == {"type": "string"}
    assert skills["type"] == "array" and skills["items"] == {"type": "string"}
    assert sections["type"] == "array" and sections["items"] == {"$ref": "#/$defs/WorkExperience"}


def test_optional_values_are_expressed_as_nullable_strings() -> None:
    contact = CV.model_json_schema()["$defs"]["ContactInfo"]["properties"]

    for name, prop in contact.items():
        assert prop["anyOf"] == [{"type": "string"}, {"type": "null"}], name


# --- descriptions are instructions for the model ------------------------------------


def _models(schema: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {"CV": schema, **schema["$defs"]}


def test_every_model_and_every_field_has_a_description() -> None:
    for model_name, node in _models(CV.model_json_schema()).items():
        assert node.get("description", "").strip(), f"{model_name} has no description"
        for field_name, prop in node["properties"].items():
            assert prop.get("description", "").strip(), f"{model_name}.{field_name}"


def test_date_fields_explain_the_format() -> None:
    defs = CV.model_json_schema()["$defs"]
    date_fields = [
        defs["Education"]["properties"]["start_date"],
        defs["Education"]["properties"]["end_date"],
        defs["WorkExperience"]["properties"]["start_date"],
        defs["WorkExperience"]["properties"]["end_date"],
        defs["Certification"]["properties"]["date"],
    ]

    for prop in date_fields:
        assert "YYYY-MM" in prop["description"]
    for prop in (
        defs["Education"]["properties"]["end_date"],
        defs["WorkExperience"]["properties"]["end_date"],
    ):
        assert "Present" in prop["description"]


def test_descriptions_tell_the_model_not_to_invent_or_rewrite() -> None:
    schema = CV.model_json_schema()
    defs = schema["$defs"]

    assert "Never invent" in schema["description"]
    bullets = defs["WorkExperience"]["properties"]["bullet_points"]["description"]
    assert "exactly as written" in bullets
    assert "Do not shorten, merge, translate, rewrite or add" in bullets
    assert "date of birth" in defs["ContactInfo"]["description"]


def test_optional_fields_say_to_use_null_when_absent() -> None:
    defs = CV.model_json_schema()["$defs"]

    for model_name in ("ContactInfo", "Education", "WorkExperience"):
        for field_name, prop in defs[model_name]["properties"].items():
            if "anyOf" in prop:
                assert (
                    "Null" in prop["description"] or "null" in prop["description"]
                ), f"{model_name}.{field_name}"


# --- the schema the real OpenAI SDK sends -------------------------------------------


@pytest.mark.anyio
async def test_sdk_request_schema_meets_all_strict_mode_rules() -> None:
    schema = await captured_request_schema(CV, complete_cv_payload())

    assert_openai_strict_compatible(schema, request_schema=True)


@pytest.mark.anyio
async def test_sdk_request_marks_every_property_required_and_removes_defaults() -> None:
    schema = await captured_request_schema(CV, complete_cv_payload())

    for node in schema_nodes(schema):
        assert "default" not in node
        if node.get("type") == "object":
            assert sorted(node["required"]) == sorted(node["properties"])


@pytest.mark.anyio
async def test_sdk_request_keeps_descriptions_and_has_no_field_titles() -> None:
    schema = await captured_request_schema(CV, complete_cv_payload())

    for model_name, node in _models(schema).items():
        for field_name, prop in node["properties"].items():
            assert prop.get("description"), f"{model_name}.{field_name}"
            if "properties" not in prop:  # an inlined model keeps its class title; fields have none
                assert "title" not in prop, f"{model_name}.{field_name}"


@pytest.mark.anyio
async def test_provider_returns_a_typed_cv_from_a_complete_answer() -> None:
    transport = ScriptedTransport(completed_response(json.dumps(complete_cv_payload())))
    provider, _ = make_provider(transport)

    result = await provider.generate_structured(system="sys", user="usr", schema=CV)

    assert isinstance(result.content, CV)
    assert result.content.contact.full_name == "Ayşe Yılmaz"
    assert result.content.work_experience[0].end_date == "Present"


@pytest.mark.anyio
async def test_provider_accepts_a_strict_mode_style_answer_with_every_key_present() -> None:
    """Strict mode always returns all keys: nulls for unknown values, [] for empty lists."""
    every_key = CV.model_validate(complete_cv_payload()).model_dump()
    nothing_found = CV().model_dump()
    assert nothing_found["summary"] is None and nothing_found["education"] == []

    for payload in (every_key, nothing_found):
        transport = ScriptedTransport(completed_response(json.dumps(payload)))
        provider, _ = make_provider(transport)

        result = await provider.generate_structured(system="sys", user="usr", schema=CV)

        assert result.content.model_dump() == payload
