"""The two workflows, without HTTP: what they wire, in what order, and what they refuse."""

import asyncio
from collections.abc import Sequence
from datetime import date
from typing import Any

import pytest

from app.schemas.cv import CV
from app.schemas.decision import MatchStatus
from app.schemas.job_posting import JobPosting
from app.schemas.normalized import NormalizedCV, NormalizedJobPosting
from app.schemas.scoring import ScoringResult
from app.schemas.tailoring import TailoringResult
from app.schemas.uplift import OptimizationOutcome
from app.services.decision import DecisionEngine
from app.services.match import MatchAnalyzer, MatchOptimizer, optimization_allowed
from app.services.match.concurrent import gather_pair
from app.services.skills import HybridSkillNormalizer, SkillDictionary
from tests.optimization_samples import rewrite_all, sample_cv, sample_job
from tests.test_decision_engine import scoring_result

pytestmark = pytest.mark.anyio

DECISIONS = DecisionEngine()
NORMALIZER = HybridSkillNormalizer(SkillDictionary.bundled())
CV_ = sample_cv()
JOB = sample_job()
DAY = date(2026, 10, 1)


# === gather_pair: both at once, and a failure stops the other =======================


async def test_both_jobs_run_at_the_same_time_and_both_results_come_back() -> None:
    first_started, second_started = asyncio.Event(), asyncio.Event()

    async def first() -> str:
        first_started.set()
        await asyncio.wait_for(second_started.wait(), 1)  # waits for the other: only works together
        return "one"

    async def second() -> int:
        second_started.set()
        await asyncio.wait_for(first_started.wait(), 1)
        return 2

    assert await gather_pair(first(), second()) == ("one", 2)


async def test_when_one_fails_the_other_is_cancelled_and_nothing_is_left_running() -> None:
    cancelled = asyncio.Event()
    before = len(asyncio.all_tasks())

    async def slow() -> None:
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    async def fails() -> None:
        await asyncio.sleep(0)
        raise ValueError("the first failure")

    with pytest.raises(ValueError, match="the first failure"):
        await gather_pair(slow(), fails())

    assert cancelled.is_set()
    assert len(asyncio.all_tasks()) == before


async def test_when_the_caller_is_cancelled_both_jobs_are_cancelled() -> None:
    stopped: list[str] = []

    async def job(name: str) -> None:
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            stopped.append(name)
            raise

    task = asyncio.ensure_future(gather_pair(job("a"), job("b")))
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert sorted(stopped) == ["a", "b"]


# === the rule of the gate ===========================================================


@pytest.mark.parametrize(
    ("score", "status", "allowed"),
    [
        (0, MatchStatus.LOCKED, True),
        (64, MatchStatus.LOCKED, True),
        (65, MatchStatus.WARNING_ACTIVE, True),
        (79, MatchStatus.WARNING_ACTIVE, True),
        (80, MatchStatus.APPROVED, True),
        (100, MatchStatus.APPROVED, True),
    ],
)
def test_every_band_may_be_optimized(
    score: int, status: MatchStatus, allowed: bool
) -> None:
    decision = DECISIONS.decide(scoring_result(score))

    assert decision.status is status and optimization_allowed(decision) is allowed


# === the analyzer ===================================================================


class Parser:
    def __init__(self, started: asyncio.Event, other: asyncio.Event) -> None:
        self.texts: list[str] = []
        self._started, self._other = started, other

    async def parse(self, text: str) -> JobPosting:
        self.texts.append(text)
        self._started.set()
        await asyncio.wait_for(self._other.wait(), 1)  # the CV is being normalized meanwhile
        return JOB


class WatchingNormalizer:
    """The real normalizer, which says when it was asked to normalize the CV's skills."""

    def __init__(self, cv_started: asyncio.Event, parse_started: asyncio.Event) -> None:
        self._cv_started, self._parse_started = cv_started, parse_started

    async def normalize(self, skills: Sequence[str]) -> Any:
        if "Kubernetes" not in skills:  # (the CV's skills, not the posting's)
            self._cv_started.set()
            await asyncio.wait_for(self._parse_started.wait(), 1)
        return await NORMALIZER.normalize(skills)


class Scoring:
    def __init__(self, score: int) -> None:
        self.score_value = score
        self.calls: list[dict[str, Any]] = []

    async def score(
        self, job: NormalizedJobPosting, cv: NormalizedCV, **kwargs: Any
    ) -> ScoringResult:
        self.calls.append(kwargs)
        return scoring_result(self.score_value, ("Kubernetes",) if self.score_value < 65 else ())


async def test_the_posting_is_read_while_the_skills_of_the_cv_are_normalized() -> None:
    parse_started, cv_started = asyncio.Event(), asyncio.Event()
    parser = Parser(parse_started, cv_started)
    analyzer = MatchAnalyzer(
        parser, WatchingNormalizer(cv_started, parse_started), Scoring(85), DECISIONS
    )

    result = await analyzer.analyze(
        CV_, "the posting text", language="en", as_of=DAY
    )  # deadlocks if sequential

    assert parser.texts == ["the posting text"] and result.job == JOB


async def test_the_analyzer_scores_the_normalized_pair_on_the_given_day_and_decides() -> None:
    parse_started, cv_started = asyncio.Event(), asyncio.Event()
    scoring = Scoring(70)
    analyzer = MatchAnalyzer(
        Parser(parse_started, cv_started),
        WatchingNormalizer(cv_started, parse_started),
        scoring,
        DECISIONS,
    )

    result = await analyzer.analyze(CV_, "text", language="en", as_of=DAY)

    assert scoring.calls == [{"language": "en", "as_of": DAY}]
    assert (result.scoring.score, result.decision.status) == (70, MatchStatus.WARNING_ACTIVE)
    assert result.optimization_allowed is True and result.decision.optimization_unlocked is False


@pytest.mark.parametrize(("score", "allowed"), [(0, True), (30, True), (70, True), (90, True)])
async def test_the_analysis_says_whether_the_optimization_is_allowed(
    score: int, allowed: bool
) -> None:
    parse_started, cv_started = asyncio.Event(), asyncio.Event()
    analyzer = MatchAnalyzer(
        Parser(parse_started, cv_started),
        WatchingNormalizer(cv_started, parse_started),
        Scoring(score),
        DECISIONS,
    )

    assert (await analyzer.analyze(CV_, "text")).optimization_allowed is allowed


# === the optimizer ==================================================================


class Pipeline:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def run(self, cv: CV, job: JobPosting, **kwargs: Any) -> OptimizationOutcome:
        self.calls.append(kwargs)
        tailoring = TailoringResult(
            status="unchanged", cv=cv, optimized=rewrite_all(cv), attempts=0
        )
        return OptimizationOutcome(cv=cv, tailoring=tailoring, baseline=scoring_result(75))


def optimizer(score: int) -> tuple[MatchOptimizer, Scoring, Pipeline]:
    scoring, pipeline = Scoring(score), Pipeline()
    return MatchOptimizer(NORMALIZER, scoring, DECISIONS, pipeline), scoring, pipeline


@pytest.mark.parametrize("score", [0, 10, 40, 64, 65, 79, 80, 100])
async def test_every_band_goes_through_to_the_pipeline_once(score: int) -> None:
    match, _, pipeline = optimizer(score)

    result = await match.optimize(CV_, JOB, company_name="Acme", language="en", as_of=DAY)

    assert pipeline.calls == [{"company_name": "Acme", "language": "en", "as_of": DAY}]
    assert result.decision.score == score and result.outcome.cv == CV_


async def test_the_gate_and_the_pipeline_use_the_same_day() -> None:
    match, scoring, pipeline = optimizer(85)

    await match.optimize(CV_, JOB, language="en")  # no day given: today, read once

    assert scoring.calls[0]["as_of"] == pipeline.calls[0]["as_of"] == date.today()
