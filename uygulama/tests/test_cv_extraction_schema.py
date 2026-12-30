"""Tests for CVExtraction, the schema the model answers with when it reads CV text."""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.cv import CV
from app.schemas.cv_extraction import CVExtraction
from tests.cv_samples import complete_cv_payload, extraction_answer
from tests.json_schema_rules import (
    assert_openai_strict_compatible,
    captured_request_schema,
    measure,
    schema_nodes,
)


def test_a_cv_answer_is_valid() -> None:
    result = CVExtraction.model_validate(extraction_answer(complete_cv_payload()))

    assert result.is_cv is True
    assert isinstance(result.cv, CV)
    assert result.cv.contact.full_name == "Ayşe Yılmaz"


def test_a_not_a_cv_answer_has_no_cv() -> None:
    result = CVExtraction.model_validate({"is_cv": False, "cv": None})

    assert result.is_cv is False
    assert result.cv is None


def test_cv_defaults_to_none() -> None:
    assert CVExtraction.model_validate({"is_cv": False}).cv is None


def test_a_cv_is_required_when_is_cv_is_true() -> None:
    with pytest.raises(ValidationError) as info:
        CVExtraction.model_validate({"is_cv": True, "cv": None})

    assert "cv must be provided when is_cv is true" in str(info.value)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"cv": complete_cv_payload()},
        {"is_cv": "maybe", "cv": None},
        {"is_cv": 1.5, "cv": None},
        {"is_cv": True, "cv": "a CV as text"},
        {"is_cv": True, "cv": [1, 2]},
        {"is_cv": False, "cv": None, "reason": "it is a recipe"},
    ],
)
def test_invalid_answers_are_rejected(payload: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        CVExtraction.model_validate(payload)


def test_errors_inside_the_cv_carry_the_full_field_path() -> None:
    bad = extraction_answer({"work_experience": [{"bullet_points": ["x"]}]})

    with pytest.raises(ValidationError) as info:
        CVExtraction.model_validate(bad)

    assert [tuple(e["loc"]) for e in info.value.errors()] == [("cv", "work_experience", 0)]


def test_is_cv_is_the_first_property_so_the_model_decides_before_it_extracts() -> None:
    schema = CVExtraction.model_json_schema()

    assert list(schema["properties"]) == ["is_cv", "cv"]


def test_descriptions_tell_the_model_what_to_do_for_text_that_is_not_a_cv() -> None:
    schema = CVExtraction.model_json_schema()

    assert "recipe" in schema["properties"]["is_cv"]["description"]
    assert "null" in schema["properties"]["cv"]["description"]
    assert "Never create CV data" in schema["properties"]["cv"]["description"]
    assert all(prop.get("description") for prop in schema["properties"].values())


def test_exported_schema_meets_the_openai_structured_output_rules() -> None:
    assert_openai_strict_compatible(CVExtraction.model_json_schema(), request_schema=False)


def test_schema_stays_small_and_shallow() -> None:
    properties, depth = measure(CVExtraction.model_json_schema())

    assert properties <= 70  # 100 is the OpenAI limit (60 before the S7-1 sections)
    assert depth <= 4  # 5 is the OpenAI limit (3 before the S7-1 skill groups)


def test_cv_is_nullable_as_value_or_null() -> None:
    cv_property = CVExtraction.model_json_schema()["properties"]["cv"]

    assert {"type": "null"} in cv_property["anyOf"]
    assert {"$ref": "#/$defs/CV"} in cv_property["anyOf"]


@pytest.mark.anyio
async def test_schema_sent_by_the_real_sdk_is_strict_mode_compatible() -> None:
    schema = await captured_request_schema(CVExtraction, extraction_answer(complete_cv_payload()))

    assert_openai_strict_compatible(schema, request_schema=True)
    for node in schema_nodes(schema):
        assert "default" not in node
    assert json.dumps(schema)  # serializable
