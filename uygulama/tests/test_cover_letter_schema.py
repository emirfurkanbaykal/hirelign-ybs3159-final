"""Tests for the cover letter schemas: three paragraphs, nothing else."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.cover_letter import CoverLetter, CoverLetterDraft, CoverLetterResult, LetterBrief
from app.services.cover_letter import assemble
from tests.cover_letter_samples import CV_, brief, draft
from tests.json_schema_rules import (
    assert_openai_strict_compatible,
    captured_request_schema,
    measure,
)
from tests.optimization_samples import sample_cv

pytestmark = pytest.mark.anyio


def letter() -> CoverLetter:
    return assemble(draft().paragraphs, CV_, brief(), ["Python"])


def test_the_model_has_exactly_one_field_per_paragraph() -> None:
    assert set(CoverLetterDraft.model_fields) == {
        "hook", "value_proposition", "call_to_action", "skills_highlighted",
    }  # fmt: skip
    assert len(draft().paragraphs) == 3


@pytest.mark.parametrize("field", ["hook", "value_proposition", "call_to_action"])
@pytest.mark.parametrize("bad", ["", "   ", "First part.\n\nSecond part.", "One.\nTwo."])
def test_a_paragraph_is_one_non_blank_block(field: str, bad: str) -> None:
    data = draft().model_dump() | {field: bad}

    with pytest.raises(ValidationError):
        CoverLetterDraft.model_validate(data)


def test_unknown_fields_are_rejected_so_the_model_cannot_add_a_fourth_paragraph() -> None:
    with pytest.raises(ValidationError):
        CoverLetterDraft.model_validate(draft().model_dump() | {"extra_paragraph": "More text."})


def test_the_schema_meets_the_openai_structured_output_rules() -> None:
    assert_openai_strict_compatible(CoverLetterDraft.model_json_schema(), request_schema=False)
    properties, depth = measure(CoverLetterDraft.model_json_schema())
    assert properties <= 6 and depth <= 2


async def test_the_schema_the_sdk_really_sends_meets_the_rules() -> None:
    sent = await captured_request_schema(CoverLetterDraft, draft().model_dump(mode="json"))

    assert_openai_strict_compatible(sent, request_schema=True)


def test_every_field_is_described_for_the_model() -> None:
    schema = CoverLetterDraft.model_json_schema()

    assert all(prop.get("description") for prop in schema["properties"].values())


def test_the_finished_letter_has_exactly_three_paragraphs() -> None:
    assert len(letter().paragraphs) == 3
    data = letter().model_dump()
    for paragraphs in (data["paragraphs"][:2], [*data["paragraphs"], "A fourth."], ["a", "b", " "]):
        with pytest.raises(ValidationError):
            CoverLetter.model_validate(data | {"paragraphs": paragraphs})


def test_a_letter_cannot_be_changed_and_survives_json() -> None:
    result = letter()

    with pytest.raises(ValidationError):
        result.content = "other"  # type: ignore[misc]
    assert CoverLetter.model_validate_json(result.model_dump_json()) == result


def test_the_brief_is_frozen_and_strict() -> None:
    with pytest.raises(ValidationError):
        brief().company_name = "Other"  # type: ignore[misc]
    with pytest.raises(ValidationError):
        LetterBrief.model_validate(brief().model_dump() | {"language": "de"})


# === CoverLetterResult ======================================================================

DONE: dict[str, Any] = {"status": "generated", "letter": letter(), "attempts": 1}
FALLBACK: dict[str, Any] = {
    "status": "fallback", "letter": letter(), "attempts": 3,
    "warning": "Plain letter.", "fallback_reason": "hallucination",
}  # fmt: skip
UNAVAILABLE: dict[str, Any] = {
    "status": "unavailable", "attempts": 3, "warning": "No letter.",
    "fallback_reason": "rule_violation",
}  # fmt: skip


def test_the_three_valid_shapes() -> None:
    assert CoverLetterResult.model_validate(DONE).warning is None
    assert CoverLetterResult.model_validate(FALLBACK).letter is not None
    assert CoverLetterResult.model_validate(UNAVAILABLE).letter is None


@pytest.mark.parametrize(
    ("base", "changes"),
    [
        (DONE, {"letter": None}),
        (DONE, {"warning": "x"}),
        (DONE, {"fallback_reason": "hallucination"}),
        (DONE, {"attempts": 0}),
        (FALLBACK, {"warning": None}),
        (FALLBACK, {"fallback_reason": None}),
        (FALLBACK, {"attempts": 0}),
        (FALLBACK, {"letter": None}),
        (UNAVAILABLE, {"letter": letter()}),
        (UNAVAILABLE, {"warning": None}),
        (DONE, {"status": "unknown"}),
    ],
)
def test_a_result_whose_fields_contradict_each_other_is_rejected(
    base: dict[str, Any], changes: dict[str, Any]
) -> None:
    with pytest.raises(ValidationError):
        CoverLetterResult.model_validate(base | changes)


def test_the_sample_cv_has_a_name_for_the_signature() -> None:
    assert sample_cv().contact.full_name == "Ayşe Yılmaz"
