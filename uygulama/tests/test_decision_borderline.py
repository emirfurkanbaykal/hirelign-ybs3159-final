"""Tests for the honesty notes of the decision: borderline scores and unchecked experience."""

import pytest
from pydantic import ValidationError

from app.schemas.decision import DecisionResult
from app.services.decision import DecisionEngine
from tests.test_decision_engine import scoring_result

ENGINE = DecisionEngine()


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        (61, None),
        (62, None),
        (63, ("up", 2)),
        (64, ("up", 1)),
        (65, ("down", 1)),
        (66, ("down", 2)),
        (67, None),
        (77, None),
        (78, ("up", 2)),
        (79, ("up", 1)),
        (80, ("down", 1)),
        (81, ("down", 2)),
        (82, None),
        (100, None),
        (0, None),
    ],
)
def test_a_score_two_points_or_less_from_a_boundary_is_borderline(
    score: int, expected: tuple[str, int] | None
) -> None:
    assert ENGINE.borderline(score) == expected
    decision = ENGINE.decide(scoring_result(score))
    assert decision.borderline == (expected[0] if expected else None)


def test_a_missing_critical_skill_is_never_a_few_points_from_green() -> None:
    decision = ENGINE.decide(scoring_result(79, ("Kubernetes",)), language="en")

    assert decision.borderline is None
    assert "below the next band" not in decision.user_message
    assert "Kubernetes" in decision.user_message


def test_a_missing_critical_skill_does_not_hide_the_way_down() -> None:
    decision = ENGINE.decide(scoring_result(65, ("Kubernetes",)), language="en")

    assert decision.borderline == "down"


def test_the_borderline_message_says_the_result_is_tentative_in_both_languages() -> None:
    up_en = ENGINE.decide(scoring_result(64), language="en").user_message
    down_tr = ENGINE.decide(scoring_result(80), language="tr").user_message
    one = ENGINE.decide(scoring_result(80), language="en").user_message

    assert "only 1 point below the next band" in up_en and "already have" in up_en
    assert "1 puan uzaklıkta" in down_tr and "kesin değil" in down_tr
    assert "1 point above the band below" in one
    assert "point" not in ENGINE.decide(scoring_result(90), language="en").user_message


def test_a_margin_of_zero_turns_the_flag_off() -> None:
    engine = DecisionEngine(borderline_margin=0)

    assert all(engine.borderline(score) is None for score in range(101))


@pytest.mark.parametrize("margin", [-1, 8, 2.0, True, None])
def test_a_wrong_margin_is_refused(margin: object) -> None:
    with pytest.raises(ValueError):
        DecisionEngine(borderline_margin=margin)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("status", "color", "unlocked", "borderline"),
    [("APPROVED", "GREEN", True, "up"), ("LOCKED", "RED", False, "down")],
)
def test_the_schema_refuses_a_direction_that_has_no_band(
    status: str, color: str, unlocked: bool, borderline: str
) -> None:
    with pytest.raises(ValidationError):
        DecisionResult(
            score=50,
            status=status,
            color_code=color,
            user_message="x",
            optimization_unlocked=unlocked,
            borderline=borderline,
        )


def test_unchecked_experience_is_named_without_blaming_the_person() -> None:
    result = scoring_result(70, required_years=5, verified=False)

    turkish = ENGINE.decide(result).user_message
    english = ENGINE.decide(result, language="en").user_message

    assert "en az 5 yıl" in turkish and "skor bunu hesaba katmadı" in turkish
    assert "Deneyim süreniz" not in turkish
    assert "did not let us count yours" in english and "Add start and end dates" in english


def test_checked_or_absent_experience_adds_no_note() -> None:
    checked = scoring_result(70, required_years=3, found_years=5.0, verified=True)
    absent = scoring_result(70)

    for result in (checked, absent):
        assert "hesaplayamadığımız" not in ENGINE.decide(result).user_message


def test_a_green_score_names_an_experience_shortfall() -> None:
    result = scoring_result(85, required_years=5, found_years=4.5, verified=True, multiplier=0.95)

    assert "Deneyim süren 4,5 yıl" in ENGINE.decide(result).user_message
    assert "Your experience is 4.5 years" in ENGINE.decide(result, language="en").user_message
