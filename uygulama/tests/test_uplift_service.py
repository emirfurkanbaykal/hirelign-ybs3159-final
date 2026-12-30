"""Tests for the uplift arithmetic and the service that re-scores with the same engine."""

from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.cv import CV
from app.schemas.scoring import ExperienceCheck, ScoreBreakdown, ScoringResult
from app.schemas.uplift import ScoreUpliftResult, StuffedKeyword, StuffingReport
from app.services.embeddings import EmbeddingCache, EmbeddingService, SemanticMatcher
from app.services.scoring import ScoringConfig, ScoringService
from app.services.skills import HybridSkillNormalizer, SkillDictionary, normalize_job_posting
from app.services.uplift import (
    StuffingConfig,
    UpliftService,
    build_uplift,
    surface_evidenced_skills,
)
from tests.embedding_fakes import ToyMultilingualEmbedder
from tests.optimization_samples import sample_cv
from tests.uplift_samples import uplift_job

pytestmark = pytest.mark.anyio

DICTIONARY = SkillDictionary.bundled()
NORMALIZER = HybridSkillNormalizer(DICTIONARY)
CLEAN = StuffingReport(detected=False, keywords=[], penalty=0)


def scoring_of(score: int) -> ScoringResult:
    return ScoringResult(
        score=score,
        missing_critical_skills=[],
        improvable_points=[],
        rationale="explained",
        breakdown=ScoreBreakdown(
            mandatory_total=1, mandatory_met=1, preferred_total=0, preferred_met=0,
            skill_score=float(score), critical_penalty=0.0,
            experience=ExperienceCheck(
                required_years=None, found_years=None, verified=True, multiplier=1.0
            ),
            ceiling_applied=False, cap_applied=False, raw_score=float(score), gaps=[],
        ),
    )  # fmt: skip


def stuffed(count: int) -> StuffingReport:
    keywords = [
        StuffedKeyword(keyword=f"K{n}", mentions=9, allowed=2, where="summary")
        for n in range(count)
    ]
    return StuffingReport(detected=count > 0, keywords=keywords, penalty=min(25, 5 * count))


def engine(config: ScoringConfig | None = None) -> ScoringService:
    matcher = SemanticMatcher(
        EmbeddingService(ToyMultilingualEmbedder(), EmbeddingCache(999)), threshold=0.85
    )
    return ScoringService(matcher, config=config or ScoringConfig())


# === the delta is an absolute difference in points ====================================


@pytest.mark.parametrize(
    ("old", "new", "delta"),
    [
        (70, 85, 15),
        (50, 60, 10),
        (0, 100, 100),
        (100, 0, -100),
        (80, 80, 0),
        (30, 29, -1),
        (99, 100, 1),
    ],
)
def test_the_delta_is_the_plain_difference_in_points(old: int, new: int, delta: int) -> None:
    result = build_uplift(scoring_of(old), scoring_of(new), CLEAN, [], "en")

    assert (result.original_score, result.optimized_score, result.delta) == (old, new, delta)


def test_the_delta_is_not_a_relative_percentage() -> None:
    result = build_uplift(scoring_of(50), scoring_of(60), CLEAN, [], "en")

    assert result.delta == 10  # not 20 (%)
    assert "+10 points" in result.message and "20" not in result.message


def test_the_stuffing_penalty_lowers_the_optimized_score_and_so_the_delta() -> None:
    result = build_uplift(scoring_of(70), scoring_of(85), stuffed(2), [], "en")

    assert (result.score_before_penalty, result.optimized_score, result.delta) == (85, 75, 5)
    assert result.optimized_scoring.score == 85  # the engine's own result is kept as it was


def test_the_penalty_cannot_push_the_score_below_zero_and_the_delta_can_be_negative() -> None:
    result = build_uplift(scoring_of(40), scoring_of(3), stuffed(5), [], "tr")

    assert (result.optimized_score, result.delta) == (0, -40)


def test_the_message_says_the_direction_in_both_languages() -> None:
    up = build_uplift(scoring_of(70), scoring_of(85), CLEAN, ["pytest"], "tr").message
    same = build_uplift(scoring_of(70), scoring_of(70), CLEAN, [], "en").message
    down = build_uplift(scoring_of(70), scoring_of(66), CLEAN, [], "en").message

    assert up.startswith("Uyum skorun %70 → %85: +15 puan.") and "pytest" in up
    assert same == "Your match score did not change (70%): 0 points."
    assert down == "Your match score went from 70% to 66%: -4 points."


def test_the_message_names_the_stuffed_keywords_and_the_penalty() -> None:
    message = build_uplift(scoring_of(70), scoring_of(85), stuffed(2), [], "en").message

    assert "K0, K1" in message and "10 points were taken off" in message
    assert "K0" in build_uplift(scoring_of(70), scoring_of(85), stuffed(1), [], "tr").message


# === the uplift result is consistent ==================================================


def result_data() -> dict[str, Any]:
    return build_uplift(scoring_of(70), scoring_of(85), CLEAN, [], "en").model_dump()


@pytest.mark.parametrize(
    "changes",
    [
        {"delta": 99},  # does not match the two scores
        {"optimized_score": 90, "delta": 20},  # not the score before the penalty minus the penalty
        {"score_before_penalty": 80, "optimized_score": 80, "delta": 10},  # not the engine's score
        {"original_score": 101},
        {"delta": -101},
        {"message": ""},
        {"extra": 1},
    ],
)
def test_a_result_whose_numbers_disagree_is_rejected(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ScoreUpliftResult.model_validate(result_data() | changes)


# === the service uses one engine for both scores ======================================


async def measured(
    original: CV, optimized: CV, *, scoring: ScoringService | None = None, **kwargs: Any
) -> ScoreUpliftResult:
    job = await normalize_job_posting(uplift_job(), NORMALIZER)
    service = UpliftService(scoring or engine(), NORMALIZER)
    return await service.measure(job, original, optimized, as_of=date(2026, 10, 1), **kwargs)


async def test_the_same_cv_scores_the_same_and_gains_nothing() -> None:
    cv = sample_cv()

    result = await measured(cv, cv.model_copy(deep=True))

    assert result.delta == 0 and result.original_score == result.optimized_score == 70
    assert result.stuffing.detected is False and result.surfaced_skills == []


async def test_a_rewrite_of_the_sentences_alone_cannot_change_the_score() -> None:
    original = sample_cv()
    reworded = original.model_copy(deep=True)
    reworded.work_experience[0].bullet_points = [
        "Developed REST APIs in Python with FastAPI for 20 internal teams.",
        "Reduced report generation from 12 minutes to 3 minutes by rewriting SQL queries.",
        "Containerized services with Docker.",
    ]

    assert (await measured(original, reworded)).delta == 0  # the engine reads skills, not sentences


async def test_surfacing_a_skill_the_experience_names_raises_the_score_by_the_formula() -> None:
    original = sample_cv()
    surfaced, added = surface_evidenced_skills(original, original, uplift_job(), DICTIONARY)

    result = await measured(original, surfaced, surfaced=added)

    # 3 of 4 mandatory skills (pytest missing): 80*0.75 + 20 - 10 = 70; with pytest: 100.
    assert (result.original_score, result.optimized_score, result.delta) == (70, 100, 30)
    assert (
        result.surfaced_skills == ["pytest"]
        and result.optimized_scoring.missing_critical_skills == []
    )


async def test_both_scores_use_the_same_weights() -> None:
    original = sample_cv()
    surfaced, _ = surface_evidenced_skills(original, original, uplift_job(), DICTIONARY)

    default = await measured(original, surfaced)
    harsher = await measured(
        original, surfaced, scoring=engine(ScoringConfig(critical_penalty=0.0))
    )

    assert (default.original_score, default.optimized_score) == (70, 100)
    assert (harsher.original_score, harsher.optimized_score) == (79, 100)  # the ceiling still holds
    assert harsher.delta == 21


async def test_the_reference_date_is_the_same_for_both_cvs() -> None:
    job = await normalize_job_posting(
        uplift_job().model_copy(update={"minimum_years_of_experience": 6}), NORMALIZER
    )
    cv = sample_cv()
    cv.work_experience[0].start_date = "2025-01"
    service = UpliftService(engine(), NORMALIZER)

    early = await service.measure(job, cv, cv.model_copy(deep=True), as_of=date(2026, 1, 1))
    late = await service.measure(job, cv, cv.model_copy(deep=True), as_of=date(2028, 1, 1))

    assert early.original_score == early.optimized_score
    assert (
        late.original_score == late.optimized_score and late.original_score > early.original_score
    )


async def test_without_a_date_the_services_own_clock_is_read_once() -> None:
    calls: list[int] = []

    def today() -> date:
        calls.append(1)
        return date(2026, 10, 1)

    job = await normalize_job_posting(uplift_job(), NORMALIZER)
    result = await UpliftService(engine(), NORMALIZER, today=today).measure(
        job, sample_cv(), sample_cv()
    )

    assert len(calls) == 1 and result.delta == 0


async def test_stuffing_found_in_the_tailored_cv_is_penalized() -> None:
    original = sample_cv()
    tailored = original.model_copy(deep=True)
    tailored.work_experience[0].bullet_points = [
        "Built APIs in " + ", ".join(["Python"] * 15) + "."
    ]

    result = await measured(original, tailored)

    assert result.stuffing.detected and result.stuffing.penalty == 5
    assert (result.score_before_penalty, result.optimized_score, result.delta) == (70, 65, -5)


async def test_stuffing_a_preferred_keyword_is_penalized_too() -> None:
    original = sample_cv()
    tailored = original.model_copy(deep=True)
    tailored.work_experience[0].bullet_points = ["Docker one.", "Docker two.", "Docker three."]

    result = await measured(original, tailored)

    assert [k.keyword for k in result.stuffing.keywords] == [
        "Docker"
    ] and result.stuffing.penalty == 5


async def test_the_stuffing_limits_of_the_service_can_be_changed() -> None:
    original = sample_cv()
    tailored = original.model_copy(deep=True)
    tailored.work_experience[0].bullet_points = ["Python one.", "Python two.", "Python three."]
    job = await normalize_job_posting(uplift_job(), NORMALIZER)

    default = await UpliftService(engine(), NORMALIZER).measure(
        job, original, tailored, as_of=date(2026, 10, 1)
    )
    lenient = await UpliftService(
        engine(), NORMALIZER, stuffing=StuffingConfig(max_mentions_per_position=5)
    ).measure(job, original, tailored, as_of=date(2026, 10, 1))

    assert default.stuffing.detected and not lenient.stuffing.detected


async def test_only_counts_are_logged(caplog: pytest.LogCaptureFixture) -> None:
    import logging

    with caplog.at_level(logging.INFO):
        await measured(sample_cv(), sample_cv())

    assert "uplift original=70 optimized=70 delta=0 surfaced=0 stuffed=0 penalty=0" in caplog.text
    for secret in ("Globex", "Python", "pytest"):
        assert secret not in caplog.text
