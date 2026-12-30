"""Tests for merging a rewrite into the CV, the TailoringResult schema and RuleViolationError."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.core.exceptions import BaseAppException
from app.core.optimization import OptimizationError, RuleViolationError
from app.schemas.cv import CV
from app.schemas.optimization import OptimizedBullet, OptimizedCV, OptimizedExperience
from app.schemas.tailoring import TailoringResult
from app.services.hallucination import build_hallucination_validator
from app.services.optimization import apply_optimization, has_text_to_rewrite, untouched
from tests.optimization_samples import good_answer, rewrite_all, sample_cv

pytestmark = pytest.mark.anyio

CV_ = sample_cv()


# === apply_optimization ===============================================================


def test_the_merge_puts_in_the_rewritten_bullets_and_keeps_everything_else() -> None:
    merged = apply_optimization(CV_, good_answer(CV_))

    assert merged.work_experience[0].bullet_points[0].startswith("Developed REST APIs")
    assert merged.work_experience[1].bullet_points == CV_.work_experience[1].bullet_points
    assert merged.work_experience[2] == CV_.work_experience[2]
    assert merged.contact == CV_.contact and merged.skills == CV_.skills


def test_the_merge_takes_names_and_dates_from_the_original_whatever_the_answer_says() -> None:
    data = rewrite_all(CV_).model_dump()
    data["work_experience"][0].update(company="Hooli", job_title="CEO")
    liar = OptimizedCV.model_validate(data)

    merged = apply_optimization(CV_, liar)

    assert merged.work_experience[0].company == "Globex Ltd"
    assert merged.work_experience[0].job_title == "Backend Developer"
    assert merged.work_experience[0].start_date == "2022-09"


def test_a_position_the_answer_has_no_bullets_for_keeps_its_original_ones() -> None:
    data = rewrite_all(CV_).model_dump()
    data["work_experience"][1]["bullet_points"] = []

    merged = apply_optimization(CV_, OptimizedCV.model_validate(data))

    assert merged.work_experience[1].bullet_points == CV_.work_experience[1].bullet_points


def test_the_summary_is_only_replaced_when_the_cv_has_one() -> None:
    rewritten = rewrite_all(CV_).model_copy(update={"summary": "Backend developer building APIs."})
    no_summary = sample_cv(summary=None)

    assert apply_optimization(CV_, rewritten).summary == "Backend developer building APIs."
    assert apply_optimization(no_summary, rewritten).summary is None


def test_an_index_the_cv_does_not_have_is_ignored_and_the_original_is_not_changed() -> None:
    extra = OptimizedExperience(
        source_index=9,
        company="Hooli",
        bullet_points=[OptimizedBullet(text="Led Hooli.", source_bullets=[0])],
    )
    answer = rewrite_all(CV_).model_copy(update={"work_experience": [extra]})
    before = CV_.model_dump()

    merged = apply_optimization(CV_, answer)

    assert merged == CV_ and merged is not CV_ and CV_.model_dump() == before


async def test_a_merged_cv_of_a_good_answer_passes_the_hallucination_validator() -> None:
    await build_hallucination_validator().validate(CV_, apply_optimization(CV_, good_answer(CV_)))


def test_has_text_to_rewrite_and_untouched() -> None:
    assert has_text_to_rewrite(CV_) and has_text_to_rewrite(CV(summary="Developer."))
    assert not has_text_to_rewrite(CV(work_experience=[{"company": "A"}]))
    bare = sample_cv(summary=None, work_experience=[{"company": "A", "job_title": "B"}])
    assert (
        untouched(bare).work_experience[0].bullet_points == [] and untouched(bare).summary is None
    )


# === TailoringResult ==================================================================

FALLBACK: dict[str, Any] = {
    "status": "fallback", "cv": CV_, "attempts": 3,
    "warning": "Could not tailor.", "fallback_reason": "hallucination",
}  # fmt: skip
OPTIMIZED: dict[str, Any] = {
    "status": "optimized", "cv": CV_, "optimized": good_answer(CV_), "attempts": 1,
}  # fmt: skip


def test_the_three_valid_shapes() -> None:
    assert TailoringResult.model_validate(FALLBACK).optimized is None
    assert TailoringResult.model_validate(OPTIMIZED).warning is None
    assert TailoringResult(status="unchanged", cv=CV_, optimized=untouched(CV_), attempts=0)


@pytest.mark.parametrize(
    "changes",
    [
        {"warning": None},
        {"fallback_reason": None},
        {"optimized": good_answer(CV_)},
        {"attempts": 0},
        {"status": "optimized", "optimized": None, "warning": None, "fallback_reason": None},
        {
            "status": "optimized",
            "optimized": good_answer(CV_),
            "attempts": 0,
            "warning": None,
            "fallback_reason": None,
        },
        {"status": "optimized", "optimized": good_answer(CV_), "attempts": 1},
        {
            "status": "unchanged",
            "optimized": good_answer(CV_),
            "attempts": 2,
            "warning": None,
            "fallback_reason": None,
        },
        {"status": "unknown"},
        {"fallback_reason": "because"},
        {"attempts": -1},
        {"extra": 1},
    ],
)
def test_a_result_whose_fields_contradict_each_other_is_rejected(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        TailoringResult.model_validate(FALLBACK | changes)


def test_a_result_cannot_be_changed_and_survives_json() -> None:
    result = TailoringResult.model_validate(OPTIMIZED)

    with pytest.raises(ValidationError):
        result.status = "fallback"  # type: ignore[misc]
    assert TailoringResult.model_validate_json(result.model_dump_json()) == result


# === RuleViolationError ===============================================================


def test_the_rule_violation_error_counts_its_problems_without_quoting_them() -> None:
    error = RuleViolationError(["work_experience[0]: a skill 'Kafka' ...", "summary: too long"])

    assert error.problems == ("work_experience[0]: a skill 'Kafka' ...", "summary: too long")
    assert "2 rule(s)" in error.message and "Kafka" not in error.message
    assert (error.code, error.http_status) == ("optimization_rule_violation", 502)
    assert isinstance(error, OptimizationError) and isinstance(error, BaseAppException)


def test_a_rule_violation_without_problems_is_a_programming_error() -> None:
    with pytest.raises(ValueError, match="at least one"):
        RuleViolationError([])
