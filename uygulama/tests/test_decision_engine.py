"""Tests for the traffic-light decision engine (S2-6): boundaries, clamping, strict input."""

import ast
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError

from app.core.config import APPROVED_THRESHOLD, LOCKED_THRESHOLD, Settings
from app.core.decision import DecisionError, DecisionMaker, InvalidScoreError
from app.core.exceptions import ValidationAppError
from app.schemas.decision import COLOR_OF_STATUS, DecisionResult, MatchStatus
from app.schemas.scoring import ExperienceCheck, ScoreBreakdown, ScoringResult
from app.services.decision import DecisionEngine, build_decision_engine, clamp_score
from tests.golden_set.schema import STATUS_BANDS, status_for_score
from tests.golden_set.schema import MatchStatus as GoldenStatus

ROOT = Path(__file__).resolve().parent.parent
ENGINE = DecisionEngine()
LOCKED, WARNING, APPROVED = MatchStatus.LOCKED, MatchStatus.WARNING_ACTIVE, MatchStatus.APPROVED


def scoring_result(
    score: int,
    missing: tuple[str, ...] = (),
    improvable: tuple[str, ...] = (),
    *,
    required_years: int | None = None,
    found_years: float | None = None,
    verified: bool = True,
    multiplier: float = 1.0,
) -> ScoringResult:
    return ScoringResult(
        score=score,
        missing_critical_skills=list(missing),
        improvable_points=list(improvable),
        rationale="Score explained.",
        breakdown=ScoreBreakdown(
            mandatory_total=len(missing) + 3,
            mandatory_met=3,
            preferred_total=len(improvable),
            preferred_met=0,
            skill_score=float(score),
            critical_penalty=10.0 * len(missing),
            experience=ExperienceCheck(
                required_years=required_years,
                found_years=found_years,
                verified=verified,
                multiplier=multiplier,
            ),
            ceiling_applied=False,
            cap_applied=False,
            raw_score=float(score),
            gaps=[],
        ),
    )


# === the three tiers and their boundaries =============================================


@pytest.mark.parametrize(
    ("score", "status", "color"),
    [
        (0, LOCKED, "RED"),
        (1, LOCKED, "RED"),
        (64, LOCKED, "RED"),
        (65, WARNING, "YELLOW"),
        (66, WARNING, "YELLOW"),
        (79, WARNING, "YELLOW"),
        (80, APPROVED, "GREEN"),
        (81, APPROVED, "GREEN"),
        (99, APPROVED, "GREEN"),
        (100, APPROVED, "GREEN"),
    ],
)
def test_the_boundary_values_fall_into_the_right_tier(
    score: int, status: MatchStatus, color: str
) -> None:
    decision = ENGINE.decide(scoring_result(score))

    assert ENGINE.classify(score) is status
    assert (decision.status, decision.color_code, decision.score) == (status, color, score)
    assert decision.optimization_unlocked is (status is APPROVED)
    assert decision.user_message


def test_every_score_belongs_to_exactly_one_tier_without_gaps_or_overlaps() -> None:
    statuses = [ENGINE.classify(score) for score in range(101)]

    assert statuses[:65] == [LOCKED] * 65  # 0-64
    assert statuses[65:80] == [WARNING] * 15  # 65-79
    assert statuses[80:] == [APPROVED] * 21  # 80-100
    order = [LOCKED, WARNING, APPROVED]
    assert [order.index(status) for status in statuses] == sorted(order.index(s) for s in statuses)


def test_below_65_is_red_and_leaves_the_decision_to_the_person() -> None:
    for score in range(65):
        decision = ENGINE.decide(scoring_result(score, ("Kubernetes",)), language="en")

        assert decision.status == "LOCKED" and decision.color_code == "RED"
        assert "Missing skills are never added to your CV" in decision.user_message
        assert "Whether to apply is your decision." in decision.user_message
        assert not decision.optimization_unlocked


def test_from_65_to_79_is_warning_yellow_and_names_the_missing_critical_skills() -> None:
    for score in range(65, 80):
        decision = ENGINE.decide(scoring_result(score, ("Kubernetes", "Terraform")), language="en")

        assert decision.status == "WARNING_ACTIVE" and decision.color_code == "YELLOW"
        assert "Kubernetes, Terraform" in decision.user_message
        assert not decision.optimization_unlocked


def test_from_80_up_is_approved_and_green() -> None:
    for score in range(80, 101):
        decision = ENGINE.decide(scoring_result(score), language="en")

        assert decision.status == "APPROVED" and decision.color_code == "GREEN"
        assert "Most of the posting's criteria appear in your CV." in decision.user_message
        assert decision.optimization_unlocked


def test_the_status_and_color_serialize_as_plain_strings() -> None:
    body = ENGINE.decide(scoring_result(70)).model_dump(mode="json")

    assert body["status"] == "WARNING_ACTIVE" and body["color_code"] == "YELLOW"
    assert set(body) == {
        "score",
        "status",
        "color_code",
        "user_message",
        "optimization_unlocked",
        "borderline",
    }
    assert MatchStatus.LOCKED == "LOCKED"  # a str enum: compares equal to its text


def test_each_status_has_its_own_color() -> None:
    assert COLOR_OF_STATUS == {LOCKED: "RED", WARNING: "YELLOW", APPROVED: "GREEN"}
    assert len(set(COLOR_OF_STATUS.values())) == 3


def test_the_same_score_always_gives_the_same_decision() -> None:
    result = scoring_result(72, ("Kubernetes",), ("Redis",))

    decisions = [ENGINE.decide(result) for _ in range(50)]

    assert all(decision == decisions[0] for decision in decisions)


# === defensive input: clamped when out of range, rejected when not a whole number =====


@pytest.mark.parametrize(
    ("score", "status"),
    [
        (-1, LOCKED),
        (-100, LOCKED),
        (-(10**9), LOCKED),
        (101, APPROVED),
        (500, APPROVED),
        (10**9, APPROVED),
    ],
)
def test_a_score_outside_the_range_is_clamped_before_the_tiers_apply(
    score: int, status: MatchStatus
) -> None:
    assert ENGINE.classify(score) is status


def test_clamp_score_limits_a_whole_number_to_zero_to_one_hundred() -> None:
    assert [clamp_score(value) for value in (-5, 0, 50, 100, 150)] == [0, 0, 50, 100, 100]


def test_a_clamped_score_is_logged_and_an_ordinary_one_is_not(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING):
        clamp_score(50)
        assert "decision_score_clamped" not in caplog.text
        clamp_score(150)

    assert "decision_score_clamped original=150 clamped=100" in caplog.text


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "80",
        "eighty",
        64.9,
        65.0,
        80.0,
        float("nan"),
        float("inf"),
        True,
        False,
        [80],
        {"score": 80},
    ],
    ids=[
        "none",
        "numeric-string",
        "word",
        "float-below",
        "float-integral",
        "float-green",
        "nan",
        "infinity",
        "true",
        "false",
        "list",
        "dict",
    ],
)
def test_anything_that_is_not_a_whole_number_is_rejected(bad: Any) -> None:
    with pytest.raises(InvalidScoreError) as error:
        ENGINE.classify(bad)
    with pytest.raises(InvalidScoreError):
        clamp_score(bad)

    assert (error.value.code, error.value.http_status) == ("decision_invalid_score", 422)


def test_a_numpy_integer_is_a_whole_number() -> None:
    assert ENGINE.classify(np.int64(70)) is WARNING  # type: ignore[arg-type]


@pytest.mark.parametrize("not_a_result", [None, 80, "80", {"score": 80}, [80]])
def test_the_decision_needs_a_scoring_result(not_a_result: Any) -> None:
    with pytest.raises(InvalidScoreError, match="ScoringResult"):
        ENGINE.decide(not_a_result)


def test_the_errors_belong_to_the_hierarchy() -> None:
    assert issubclass(InvalidScoreError, DecisionError) and issubclass(
        DecisionError, ValidationAppError
    )
    assert (DecisionError("x").code, DecisionError("x").http_status) == ("decision_error", 422)


# === thresholds: constants, configuration, no magic numbers ===========================


def test_the_default_thresholds_are_the_constants_of_the_config_module() -> None:
    assert (LOCKED_THRESHOLD, APPROVED_THRESHOLD) == (65, 80)
    engine = DecisionEngine()

    assert (engine.locked_threshold, engine.approved_threshold) == (
        LOCKED_THRESHOLD,
        APPROVED_THRESHOLD,
    )


def test_other_thresholds_move_the_boundaries() -> None:
    engine = DecisionEngine(locked_threshold=50, approved_threshold=90)

    assert [engine.classify(score) for score in (49, 50, 89, 90)] == [
        LOCKED,
        WARNING,
        WARNING,
        APPROVED,
    ]


@pytest.mark.parametrize(
    ("locked", "approved"),
    [
        (65, 65),
        (80, 65),
        (0, 80),
        (-1, 80),
        (65, 101),
        (1, 1),
        (65.5, 80),
        (65, 80.0),
        (True, 80),
        (65, True),
    ],
)
def test_thresholds_that_would_overlap_or_leave_gaps_are_rejected(
    locked: Any, approved: Any
) -> None:
    with pytest.raises(ValueError, match="threshold"):
        DecisionEngine(locked_threshold=locked, approved_threshold=approved)


@pytest.mark.parametrize(("locked", "approved"), [(1, 2), (1, 100), (99, 100), (65, 80)])
def test_the_extreme_valid_thresholds_still_partition_every_score(
    locked: int, approved: int
) -> None:
    engine = DecisionEngine(locked_threshold=locked, approved_threshold=approved)

    counts = {status: 0 for status in MatchStatus}
    for score in range(101):
        counts[engine.classify(score)] += 1

    assert counts[LOCKED] == locked and counts[WARNING] == approved - locked
    assert counts[APPROVED] == 101 - approved and sum(counts.values()) == 101


def test_the_engine_is_built_from_the_settings(settings: Settings) -> None:
    custom = settings.model_copy(update={"locked_threshold": 40, "approved_threshold": 70})

    engine = build_decision_engine(custom)

    assert (engine.locked_threshold, engine.approved_threshold) == (40, 70)
    assert engine.classify(69) is WARNING and engine.classify(70) is APPROVED


def test_the_engine_agrees_with_the_golden_set_bands() -> None:
    assert [status.value for status in MatchStatus] == [status.value for status in GoldenStatus]
    assert STATUS_BANDS[GoldenStatus.WARNING_ACTIVE][0] == LOCKED_THRESHOLD
    assert STATUS_BANDS[GoldenStatus.APPROVED][0] == APPROVED_THRESHOLD
    for score in range(101):
        assert ENGINE.classify(score).value == status_for_score(score).value


def test_the_thresholds_are_not_hardcoded_in_the_engine_or_the_messages() -> None:
    for name in ("engine.py", "messages.py", "factory.py"):
        tree = ast.parse((ROOT / "app" / "services" / "decision" / name).read_text("utf-8"))
        numbers = {
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, int)
            and not isinstance(node.value, bool)
        }
        assert not numbers & {64, 65, 79, 80}, name


# === separation of concerns ===========================================================

FORBIDDEN_IMPORTS = {
    "openai",
    "httpx",
    "httpx2",
    "fastapi",
    "starlette",
    "streamlit",
    "numpy",
    "asyncio",
}
FORBIDDEN_APP = (
    "app.services.llm",
    "app.services.embeddings",
    "app.services.skills",
    "app.services.job_posting",
    "app.services.cv",
    "app.services.scoring",
)


def _imports(folder: Path) -> set[str]:
    found: set[str] = set()
    for path in folder.rglob("*.py"):
        tree = ast.parse(path.read_text("utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                found.add(node.module)
            assert not isinstance(node, ast.AsyncFunctionDef | ast.Await), f"{path} does I/O"
    return found


@pytest.mark.parametrize("folder", ["app/core/decision", "app/services/decision"])
def test_the_decision_code_starts_no_pipeline_and_touches_no_ui(folder: str) -> None:
    imported = _imports(ROOT / folder)

    assert not {name.split(".")[0] for name in imported} & FORBIDDEN_IMPORTS
    assert not [name for name in imported if name.startswith(FORBIDDEN_APP)]


def test_importing_the_decision_engine_loads_no_model_code() -> None:
    code = (
        "import sys; import app.services.decision, app.core.decision; "
        "heavy = {'numpy', 'openai', 'httpx', 'app.services.embeddings', 'app.services.llm'}; "
        "loaded = heavy & set(sys.modules); assert not loaded, loaded"
    )

    run = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)

    assert run.returncode == 0, run.stderr


def test_the_engine_satisfies_the_interface() -> None:
    assert isinstance(ENGINE, DecisionMaker)


# === the result model =================================================================

VALID: dict[str, Any] = {
    "score": 70,
    "status": "WARNING_ACTIVE",
    "color_code": "YELLOW",
    "user_message": "Careful.",
    "optimization_unlocked": False,
}


@pytest.mark.parametrize(
    "bad",
    [
        {"color_code": "GREEN"},
        {"status": "APPROVED"},
        {"optimization_unlocked": True},
        {"status": "APPROVED", "color_code": "GREEN", "optimization_unlocked": False},
        {"status": "LOCKED", "color_code": "RED", "optimization_unlocked": True},
        {"score": -1},
        {"score": 101},
        {"score": 70.5},
        {"user_message": ""},
        {"color_code": "BLUE"},
        {"status": "MAYBE"},
        {"extra": 1},
    ],
)
def test_a_decision_result_whose_fields_contradict_each_other_is_rejected(
    bad: dict[str, Any],
) -> None:
    with pytest.raises(ValidationError):
        DecisionResult.model_validate(VALID | bad)


def test_a_decision_result_cannot_be_changed_and_survives_json() -> None:
    result = DecisionResult.model_validate(VALID)

    with pytest.raises(ValidationError):
        result.status = APPROVED  # type: ignore[misc]
    assert DecisionResult.model_validate_json(result.model_dump_json()) == result
