"""Tests for the skill schemas: Skill, the normalized CV and posting, and the model's answer."""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.normalized import NormalizedCV, NormalizedJobPosting
from app.schemas.skill import Skill
from app.schemas.skill_normalization import SkillMatchBatch
from tests.json_schema_rules import (
    assert_openai_strict_compatible,
    captured_request_schema,
    measure,
    schema_nodes,
)


def test_a_skill_keeps_the_original_next_to_the_canonical_form() -> None:
    skill = Skill(original="K8s", canonical="kubernetes", resolution="dictionary")

    assert (skill.original, skill.canonical, skill.resolution) == (
        "K8s",
        "kubernetes",
        "dictionary",
    )


@pytest.mark.parametrize("resolution", ["dictionary", "model", "unchanged"])
def test_every_resolution_is_valid(resolution: str) -> None:
    assert (
        Skill.model_validate(
            {"original": "X", "canonical": "x", "resolution": resolution}
        ).resolution
        == resolution
    )


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (
            {"original": "K8s ", "canonical": "kubernetes", "resolution": "dictionary"},
            "leading or trailing",
        ),
        (
            {"original": " K8s", "canonical": "kubernetes", "resolution": "dictionary"},
            "leading or trailing",
        ),
        ({"original": "K8s", "canonical": "Kubernetes", "resolution": "dictionary"}, "lowercase"),
        (
            {"original": "K8s", "canonical": "kubernetes ", "resolution": "dictionary"},
            "leading or trailing",
        ),
        ({"original": "", "canonical": "kubernetes", "resolution": "dictionary"}, "at least 1"),
        ({"original": "K8s", "canonical": "", "resolution": "dictionary"}, "at least 1"),
        ({"original": "K8s", "canonical": "kubernetes", "resolution": "guess"}, "resolution"),
        ({"original": "K8s", "canonical": "kubernetes", "resolution": "dictionary", "x": 1}, "x"),
        ({"original": "K8s", "canonical": "kubernetes"}, "resolution"),
    ],
)
def test_invalid_skills_are_rejected(payload: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Skill.model_validate(payload)


def test_a_skill_cannot_be_changed_after_it_was_made() -> None:
    skill = Skill(original="K8s", canonical="kubernetes", resolution="dictionary")

    with pytest.raises(ValidationError):
        skill.canonical = "docker"  # type: ignore[misc]


def test_skills_with_the_same_content_are_equal_and_usable_in_sets() -> None:
    first = Skill(original="K8s", canonical="kubernetes", resolution="dictionary")
    second = Skill(original="K8s", canonical="kubernetes", resolution="dictionary")

    assert first == second and len({first, second}) == 1


def test_turkish_and_english_canonical_forms_are_accepted() -> None:
    assert Skill(original="Ağ Güvenliği", canonical="ağ güvenliği", resolution="unchanged")


def test_normalized_containers_hold_the_parsed_document_and_the_skills() -> None:
    skill = Skill(original="JS", canonical="javascript", resolution="dictionary")

    cv = NormalizedCV(cv=CV(), technical_skills=[skill], soft_skills=[])
    job = NormalizedJobPosting(
        posting=JobPosting(), mandatory_skills=[skill], preferred_skills=[], soft_skills=[]
    )

    assert cv.technical_skills[0].original == "JS"
    assert job.mandatory_skills[0].canonical == "javascript"


def test_normalized_containers_reject_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        NormalizedCV.model_validate({"cv": {}, "technical_skills": [], "soft_skills": [], "x": 1})


# === the model's answer ===============================================================


def test_an_answer_can_be_empty_and_defaults_to_no_matches() -> None:
    assert SkillMatchBatch().matches == []
    assert SkillMatchBatch.model_validate({"matches": []}).matches == []


def test_an_answer_lists_id_and_standard_name() -> None:
    batch = SkillMatchBatch.model_validate({"matches": [{"id": 2, "standard": "agile"}]})

    assert (batch.matches[0].id, batch.matches[0].standard) == (2, "agile")


@pytest.mark.parametrize(
    "payload",
    [
        {"matches": [{"id": "one", "standard": "agile"}]},
        {"matches": [{"id": 1}]},
        {"matches": [{"standard": "agile"}]},
        {"matches": [{"id": 1, "standard": "agile", "canonical": "agile"}]},
        {"matches": "agile"},
        {"results": []},
    ],
)
def test_wrong_answers_are_rejected(payload: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        SkillMatchBatch.model_validate(payload)


def test_every_field_of_the_answer_has_a_description_and_no_generated_title() -> None:
    schema = SkillMatchBatch.model_json_schema()
    match = schema["$defs"]["SkillMatch"]

    for properties in (schema["properties"], match["properties"]):
        for name, prop in properties.items():
            assert prop.get("description"), f"{name} has no description"
            assert "title" not in prop


def test_the_answer_schema_meets_the_openai_structured_output_rules_and_is_tiny() -> None:
    schema = SkillMatchBatch.model_json_schema()

    assert_openai_strict_compatible(schema, request_schema=False)
    properties, depth = measure(schema)
    assert properties <= 4 and depth <= 2
    assert len(json.dumps(schema)) < 1200


@pytest.mark.anyio
async def test_schema_sent_by_the_real_sdk_is_strict_mode_compatible() -> None:
    schema = await captured_request_schema(
        SkillMatchBatch, {"matches": [{"id": 0, "standard": "agile"}]}
    )

    assert_openai_strict_compatible(schema, request_schema=True)
    for node in schema_nodes(schema):
        assert "default" not in node
