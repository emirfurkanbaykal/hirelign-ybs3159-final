"""Tests for the OptimizedCV schema: small, strict, and unable to carry what must not change."""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.optimization import (
    MAX_BULLET_CHARS,
    MAX_SUMMARY_CHARS,
    OptimizedBullet,
    OptimizedCV,
    OptimizedExperience,
)
from tests.json_schema_rules import (
    assert_openai_strict_compatible,
    captured_request_schema,
    measure,
    schema_nodes,
)
from tests.optimization_samples import answer_dict, good_answer, sample_cv

BULLET: dict[str, Any] = {"text": "Developed APIs.", "source_bullets": [0], "keywords_used": []}
EXPERIENCE: dict[str, Any] = {
    "source_index": 0,
    "company": "Globex",
    "job_title": "Developer",
    "bullet_points": [BULLET],
}
ANSWER: dict[str, Any] = {"summary": None, "work_experience": [EXPERIENCE]}


def test_a_valid_answer_is_accepted_and_survives_json() -> None:
    answer = OptimizedCV.model_validate(ANSWER)

    assert answer.work_experience[0].bullet_points[0].text == "Developed APIs."
    assert OptimizedCV.model_validate_json(answer.model_dump_json()) == answer


def test_an_answer_with_nothing_in_it_is_valid() -> None:
    answer = OptimizedCV()

    assert answer.summary is None and answer.work_experience == [] and answer.all_text() == []


def test_the_schema_has_no_place_for_dates_contact_details_or_skills() -> None:
    schema = OptimizedCV.model_json_schema()

    assert set(schema["properties"]) == {"summary", "work_experience", "projects"}
    position = schema["$defs"]["OptimizedExperience"]["properties"]
    assert set(position) == {"source_index", "company", "job_title", "bullet_points"}
    project = schema["$defs"]["OptimizedProject"]["properties"]
    assert set(project) == {"source_index", "name", "bullet_points"}
    assert set(schema["$defs"]["OptimizedBullet"]["properties"]) == {
        "text",
        "source_bullets",
        "keywords_used",
    }


@pytest.mark.parametrize(
    ("model", "extra"),
    [
        (OptimizedCV, {"contact": {}}),
        (OptimizedCV, {"skills": {"technical_skills": ["Kubernetes"]}}),
        (OptimizedExperience, {"start_date": "2020-01"}),
        (OptimizedExperience, {"end_date": "2021-01"}),
        (OptimizedExperience, {"location": "Ankara"}),
        (OptimizedBullet, {"metric": "30%"}),
    ],
)
def test_the_model_cannot_add_fields_the_schema_does_not_have(
    model: Any, extra: dict[str, Any]
) -> None:
    base = {OptimizedCV: ANSWER, OptimizedExperience: EXPERIENCE, OptimizedBullet: BULLET}[model]

    with pytest.raises(ValidationError):
        model.model_validate(base | extra)


@pytest.mark.parametrize(
    "bad",
    [
        {"text": ""},
        {"text": "   "},
        {"source_bullets": []},
        {"source_bullets": [-1]},
        {"source_bullets": [0, 0]},
        {"source_bullets": ["first"]},
        {"text": None},
        {"keywords_used": "Python"},
    ],
)
def test_a_bullet_without_text_or_a_valid_source_is_rejected(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        OptimizedBullet.model_validate(BULLET | bad)


def test_a_bullet_may_cite_several_original_bullets() -> None:
    assert OptimizedBullet.model_validate(BULLET | {"source_bullets": [2, 0]}).source_bullets == [
        2,
        0,
    ]


def test_blank_keywords_are_dropped_and_null_means_none() -> None:
    assert OptimizedBullet.model_validate(
        BULLET | {"keywords_used": ["Python", " "]}
    ).keywords_used == ["Python"]
    assert OptimizedBullet.model_validate(BULLET | {"keywords_used": None}).keywords_used == []


@pytest.mark.parametrize("index", [-1, "first", None, 1.5])
def test_a_position_needs_a_valid_source_index(index: Any) -> None:
    with pytest.raises(ValidationError):
        OptimizedExperience.model_validate(EXPERIENCE | {"source_index": index})


def test_the_same_position_may_not_appear_twice() -> None:
    with pytest.raises(ValidationError, match="duplicate source_index"):
        OptimizedCV.model_validate({"work_experience": [EXPERIENCE, EXPERIENCE]})


def test_blank_text_fields_mean_not_stated() -> None:
    answer = OptimizedCV.model_validate(
        {"summary": "  ", "work_experience": [EXPERIENCE | {"company": ""}]}
    )

    assert answer.summary is None and answer.work_experience[0].company is None


def test_all_text_is_the_summary_then_every_bullet() -> None:
    answer = OptimizedCV.model_validate(
        {"summary": "A summary.", "work_experience": [EXPERIENCE, EXPERIENCE | {"source_index": 1}]}
    )

    assert answer.all_text() == ["A summary.", "Developed APIs.", "Developed APIs."]


def test_the_models_are_not_frozen_but_unknown_fields_never_pass() -> None:
    assert OptimizedCV.model_config["extra"] == "forbid"


# === the JSON schema the model is asked to follow ================================================


def test_the_exported_schema_meets_the_openai_structured_output_rules() -> None:
    assert_openai_strict_compatible(OptimizedCV.model_json_schema(), request_schema=False)


@pytest.mark.anyio
async def test_the_schema_the_real_sdk_sends_meets_the_rules() -> None:
    sent = await captured_request_schema(OptimizedCV, answer_dict(good_answer(sample_cv())))

    assert_openai_strict_compatible(sent, request_schema=True)


def test_the_schema_is_small_flat_and_has_no_titles() -> None:
    schema = OptimizedCV.model_json_schema()

    properties, depth = measure(schema)
    assert properties <= 16 and depth <= 3  # summary, positions, projects and their bullets
    assert all(
        "title" not in prop
        for node in [schema, *schema["$defs"].values()]
        for prop in node["properties"].values()
    )
    assert all(
        node.get("additionalProperties") is False for node in [schema, *schema["$defs"].values()]
    )


def test_every_field_is_described_for_the_model() -> None:
    schema = OptimizedCV.model_json_schema()

    for node in [schema, *schema["$defs"].values()]:
        for name, prop in node["properties"].items():
            assert prop.get("description"), name


def test_the_limits_are_stated_to_the_model() -> None:
    schema = json.dumps(OptimizedCV.model_json_schema())

    assert str(MAX_BULLET_CHARS) in schema and str(MAX_SUMMARY_CHARS) in schema
    assert "original" in schema


def test_no_string_length_keywords_are_used_the_strict_mode_may_reject() -> None:
    nodes = schema_nodes(OptimizedCV.model_json_schema())

    assert not any({"maxLength", "minLength", "minItems", "maxItems"} & set(node) for node in nodes)
