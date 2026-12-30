"""The tailoring loop with the preservation check (S7-2): per-item fallback, count, new sections.

The real loop, the real hallucination validator and the real rule checks run; the model is a
scripted generator or a mocked LLM. The CV is the synthetic full CV (every section of schema v2).
"""

import logging
from collections.abc import Sequence
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.optimization import OptimizedBullet, OptimizedCV
from app.schemas.scoring import ScoringResult
from app.schemas.tailoring import TailoringResult
from app.services.hallucination import build_hallucination_validator
from app.services.optimization import LLMCVGenerator, TailoringService
from app.services.optimization.context import cv_context
from tests.fakes import FakeLLMProvider
from tests.optimization_samples import (
    IMPROVABLE,
    MISSING_CRITICAL,
    poisoned_answer,
    rewrite_all,
    sample_job,
)
from tests.preservation_samples import SUMMARY, full_cv
from tests.test_decision_engine import scoring_result

pytestmark = pytest.mark.anyio

CV_ = full_cv()
JOB = sample_job()
SCORING = scoring_result(70, MISSING_CRITICAL, IMPROVABLE)
VALIDATOR = build_hallucination_validator()

REFERENCE_TEXT = [
    "Ada Example",
    "ada.example@example.com",
    "+90 555 000 00 01",
    "Ben Sample",
    "Engineering Manager",
]
FIRST = CV_.work_experience[0].bullet_points
GOOD_SUMMARY = (
    "Python and Docker backend developer with 4 years of experience; hosting costs cut by 30%."
)


class Scripted:
    """A generator that returns scripted answers and counts its calls."""

    def __init__(self, *answers: OptimizedCV, repeat: bool = False) -> None:
        self._answers = list(answers)
        self._repeat = repeat
        self.calls = 0

    async def generate(
        self, cv: CV, job: JobPosting, scoring: ScoringResult, *, feedback: Sequence[str] = ()
    ) -> OptimizedCV:
        self.calls += 1
        return self._answers[0] if self._repeat else self._answers.pop(0)


def service(generator: Any, retries: int = 2) -> TailoringService:
    return TailoringService(generator, VALIDATOR, max_retries=retries)


def answer(
    *, summary: str | None = GOOD_SUMMARY, first: Sequence[str] = tuple(FIRST), second: str = ""
) -> OptimizedCV:
    """A faithful answer with the summary, the first position and the second one chosen."""
    data = rewrite_all(CV_)
    data.summary = summary
    data.work_experience[0].bullet_points = [
        OptimizedBullet(text=text, source_bullets=[number]) for number, text in enumerate(first)
    ]
    if second:
        data.work_experience[1].bullet_points = [OptimizedBullet(text=second, source_bullets=[0])]
        data.work_experience[1].bullet_points.append(
            OptimizedBullet(text=CV_.work_experience[1].bullet_points[1], source_bullets=[1])
        )
    return data


REWORDED_SECOND = "Maintained internal REST APIs in Python."


# === a clean answer loses nothing =====================================================


async def test_a_faithful_answer_has_no_fallback_items() -> None:
    result = await service(Scripted(answer(second=REWORDED_SECOND))).tailor(CV_, JOB, SCORING)

    assert result.status == "optimized" and result.fallback_items == 0
    assert result.cv.summary == GOOD_SUMMARY
    assert result.cv.work_experience[1].bullet_points[0] == REWORDED_SECOND


# === per item: only what lost something goes back =====================================


async def test_a_position_that_loses_a_number_goes_back_and_the_rest_stays_tailored() -> None:
    sloppy = [
        "Built REST APIs in Python with FastAPI.",  # lost the 20
        FIRST[1],
        FIRST[2],
    ]
    generator = Scripted(answer(first=sloppy, second=REWORDED_SECOND))

    result = await service(generator).tailor(CV_, JOB, SCORING)

    assert result.status == "optimized" and result.fallback_items == 1
    assert result.cv.work_experience[0].bullet_points == FIRST  # back to the original
    assert result.cv.work_experience[1].bullet_points[0] == REWORDED_SECOND  # still tailored
    assert result.cv.summary == GOOD_SUMMARY
    assert generator.calls == 1  # no retry is spent on it


async def test_a_summary_that_loses_a_number_goes_back_alone() -> None:
    summary = "Python and Docker backend developer who cut hosting costs."  # lost 4 and 30

    result = await service(Scripted(answer(summary=summary, second=REWORDED_SECOND))).tailor(
        CV_, JOB, SCORING
    )

    assert result.fallback_items == 1 and result.cv.summary == SUMMARY
    assert result.cv.work_experience[1].bullet_points[0] == REWORDED_SECOND


async def test_a_summary_that_loses_a_key_skill_goes_back() -> None:
    summary = "Backend developer with 4 years of experience; hosting costs cut by 30%."

    result = await service(Scripted(answer(summary=summary))).tailor(CV_, JOB, SCORING)

    assert result.fallback_items == 1 and result.cv.summary == SUMMARY


async def test_every_failed_item_is_counted_once() -> None:
    sloppy = ["Built APIs.", FIRST[1], FIRST[2]]

    result = await service(Scripted(answer(summary="A developer.", first=sloppy))).tailor(
        CV_, JOB, SCORING
    )

    assert result.fallback_items == 2  # the summary and the first position, however many numbers
    assert result.cv.summary == SUMMARY and result.cv.work_experience[0].bullet_points == FIRST


async def test_the_answer_kept_with_the_cv_shows_what_the_cv_now_says() -> None:
    sloppy = ["Built APIs.", FIRST[1], FIRST[2]]

    result = await service(
        Scripted(answer(summary="A developer.", first=sloppy, second=REWORDED_SECOND))
    ).tailor(CV_, JOB, SCORING)

    assert result.optimized is not None
    assert result.optimized.summary == SUMMARY
    first, second = result.optimized.work_experience[:2]
    assert [bullet.text for bullet in first.bullet_points] == FIRST
    assert [bullet.source_bullets for bullet in first.bullet_points] == [[0], [1], [2]]
    assert all(bullet.keywords_used == [] for bullet in first.bullet_points)
    assert second.bullet_points[0].text == REWORDED_SECOND  # a position that passed is untouched


# === the new sections are carried over verbatim =======================================


async def test_the_new_sections_come_back_exactly_as_parsed() -> None:
    result = await service(Scripted(answer(second=REWORDED_SECOND))).tailor(CV_, JOB, SCORING)

    tailored = result.cv
    assert tailored.references == CV_.references and tailored.references
    assert tailored.leadership_and_volunteering == CV_.leadership_and_volunteering
    assert tailored.projects == CV_.projects  # role, supervisor and dates included
    assert tailored.projects[0].role == "Team lead" and tailored.projects[0].start_date == "2020-02"
    assert tailored.education == CV_.education and tailored.certifications == CV_.certifications
    assert tailored.skills == CV_.skills and tailored.contact == CV_.contact
    assert tailored.work_experience[0].start_date == CV_.work_experience[0].start_date


async def test_a_fallback_of_the_whole_loop_still_returns_the_whole_original() -> None:
    result = await service(Scripted(poisoned_answer(CV_), repeat=True), retries=1).tailor(
        CV_, JOB, SCORING
    )

    assert result.status == "fallback" and result.fallback_items == 0
    assert result.cv == CV_


async def test_the_hallucination_validator_still_rejects_a_skill_the_cv_lacks() -> None:
    generator = Scripted(poisoned_answer(CV_), answer(second=REWORDED_SECOND))

    result = await service(generator).tailor(CV_, JOB, SCORING)

    assert generator.calls == 2 and result.status == "optimized"  # the first answer was rejected
    assert "Kafka" not in str(result.cv.model_dump())


# === references never reach the model, and nothing about them is logged ===============


async def test_the_model_is_never_sent_the_references_the_supervisor_or_the_leadership() -> None:
    llm = FakeLLMProvider(answer(second=REWORDED_SECOND))

    await service(LLMCVGenerator(llm)).tailor(CV_, JOB, SCORING)

    [(_, system, user, _)] = llm.calls
    sent = system + user
    for text in (
        *REFERENCE_TEXT,
        "Prof. Example Person",
        "Example Robotics Club",
        "Vice President",
    ):
        assert text not in sent
    assert "references" not in user and "leadership" not in user
    assert "Team lead" in user and "2020-02" in user  # the project's role and dates are sent


def test_the_prompt_context_has_no_reference_even_when_the_cv_has_many() -> None:
    many = full_cv(references=[{"name": f"Person {n}", "title": "Boss"} for n in range(5)])

    context = cv_context(many)

    assert "references" not in context and "Person 3" not in str(context)
    assert set(context) == {
        "summary",
        "work_experience",
        "skills",
        "education",
        "projects",
        "certifications",
        "languages",
    }


async def test_only_counts_are_logged(caplog: pytest.LogCaptureFixture) -> None:
    sloppy = ["Built APIs.", FIRST[1], FIRST[2]]

    with caplog.at_level(logging.DEBUG):
        await service(Scripted(answer(first=sloppy))).tailor(CV_, JOB, SCORING)

    assert "fallback_items=1" in caplog.text
    logged = caplog.text
    for text in (*REFERENCE_TEXT, SUMMARY, FIRST[0], "Built APIs", "30%"):
        assert text not in logged


# === the result schema ================================================================


def test_the_count_defaults_to_zero_and_cannot_be_negative() -> None:
    base: dict[str, Any] = {"status": "optimized", "cv": CV_, "optimized": rewrite_all(CV_)}

    assert TailoringResult(**base, attempts=1).fallback_items == 0
    assert TailoringResult(**base, attempts=1, fallback_items=2).fallback_items == 2
    with pytest.raises(ValidationError):
        TailoringResult(**base, attempts=1, fallback_items=-1)


@pytest.mark.parametrize(
    "fields",
    [
        {"status": "unchanged", "optimized": rewrite_all(CV_), "attempts": 0},
        {
            "status": "fallback",
            "attempts": 1,
            "warning": "w",
            "fallback_reason": "hallucination",
        },
    ],
)
def test_only_an_optimized_cv_can_have_items_that_fell_back(fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="only an optimized CV"):
        TailoringResult(cv=CV_, fallback_items=1, **fields)
