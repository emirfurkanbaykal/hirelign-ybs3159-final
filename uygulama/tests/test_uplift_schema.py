"""Tests for the pipeline's outcome: an uplift exists exactly when the CV was optimized."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.cv import CV
from app.schemas.scoring import ScoringResult
from app.schemas.tailoring import TailoringResult
from app.schemas.uplift import OptimizationOutcome
from app.services.uplift import build_uplift
from tests.optimization_samples import good_answer, sample_cv
from tests.test_uplift_service import CLEAN, scoring_of

CV_: CV = sample_cv()
BASELINE: ScoringResult = scoring_of(70)
UPLIFT = build_uplift(BASELINE, scoring_of(85), CLEAN, [], "en")
OPTIMIZED = TailoringResult(status="optimized", cv=CV_, optimized=good_answer(CV_), attempts=1)
FALLBACK = TailoringResult(
    status="fallback",
    cv=CV_,
    attempts=3,
    warning="Could not tailor.",
    fallback_reason="hallucination",
)
UNCHANGED = TailoringResult(status="unchanged", cv=CV_, optimized=good_answer(CV_), attempts=0)


def outcome(**changes: Any) -> OptimizationOutcome:
    data: dict[str, Any] = {
        "cv": CV_,
        "tailoring": OPTIMIZED,
        "baseline": BASELINE,
        "uplift": UPLIFT,
    }
    return OptimizationOutcome.model_validate(data | changes)


def test_an_optimized_cv_comes_with_its_uplift() -> None:
    assert outcome().uplift == UPLIFT


@pytest.mark.parametrize("tailoring", [FALLBACK, UNCHANGED])
def test_a_cv_that_was_not_optimized_has_no_uplift(tailoring: TailoringResult) -> None:
    assert outcome(tailoring=tailoring, uplift=None).uplift is None
    with pytest.raises(ValidationError, match="exactly when"):
        outcome(tailoring=tailoring)


def test_an_optimized_cv_without_an_uplift_is_rejected() -> None:
    with pytest.raises(ValidationError, match="exactly when"):
        outcome(uplift=None)


def test_the_uplift_must_start_from_the_baseline_score() -> None:
    with pytest.raises(ValidationError, match="baseline"):
        outcome(baseline=scoring_of(60))


def test_an_outcome_cannot_be_changed_and_survives_json() -> None:
    result = outcome()

    with pytest.raises(ValidationError):
        result.cv = CV()  # type: ignore[misc]
    assert OptimizationOutcome.model_validate_json(result.model_dump_json()) == result
