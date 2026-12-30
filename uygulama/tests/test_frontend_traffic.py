"""The traffic light: bands, and that the page and the backend mean the same numbers."""

import pytest

from app.core.config import APPROVED_THRESHOLD, LOCKED_THRESHOLD
from app.schemas.decision import COLOR_OF_STATUS
from app.services.decision.engine import DecisionEngine
from frontend import traffic
from frontend.traffic import GREEN, RED, YELLOW, band_for, band_for_score


def test_the_limits_are_the_backends_defaults() -> None:
    assert traffic.RED_BELOW == LOCKED_THRESHOLD == 65
    assert traffic.GREEN_FROM == APPROVED_THRESHOLD == 80


@pytest.mark.parametrize(
    ("score", "band"),
    [
        (0, RED),
        (1, RED),
        (64, RED),
        (65, YELLOW),
        (72, YELLOW),
        (79, YELLOW),
        (80, GREEN),
        (95, GREEN),
        (100, GREEN),
    ],
)
def test_a_score_lands_in_its_band(score: int, band: traffic.Band) -> None:
    assert band_for_score(score) is band


def test_every_score_agrees_with_the_decision_engine() -> None:
    engine = DecisionEngine()
    for score in range(101):
        assert band_for_score(score).code == COLOR_OF_STATUS[engine.classify(score)]


@pytest.mark.parametrize("code", ["RED", "YELLOW", "GREEN"])
def test_the_color_the_backend_gives_wins_over_the_score(code: str) -> None:
    # an installation may set other limits: its decision is what locks or opens the next step
    assert band_for(code, 50).code == code
    assert band_for(code, 99).code == code


@pytest.mark.parametrize("code", [None, "", "PURPLE", "red"])
def test_without_a_usable_color_the_score_decides(code: str | None) -> None:
    assert band_for(code, 30) is RED
    assert band_for(code, 70) is YELLOW
    assert band_for(code, 90) is GREEN


def test_the_three_bands_look_different_and_say_it_in_words() -> None:
    bands = (RED, YELLOW, GREEN)
    assert len({b.label for b in bands}) == 3
    assert len({b.badge_color for b in bands}) == 3
    assert len({b.icon for b in bands}) == 3
    assert {b.badge_color for b in bands} == {"red", "orange", "green"}
    assert all(b.next_step for b in bands)
    assert "locked" in RED.next_step.lower()
