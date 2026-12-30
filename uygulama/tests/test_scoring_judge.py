"""The judge inside the scoring service (S6-3), and the case that started it: a CV with "CNN" and a
posting that asks for "CNN" and "image-based AI systems"."""

from collections.abc import Sequence
from typing import Any

import pytest

from app.core.config import Settings
from app.core.llm import LLMUnavailableError
from app.core.text import fold
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.matching import RequirementMatch
from app.schemas.skill import Skill
from app.services.judge import LLMRequirementJudge
from app.services.scoring import ScoringService, build_scoring_service
from app.services.skills import (
    HybridSkillNormalizer,
    SkillDictionary,
    normalize_cv,
    normalize_job_posting,
)
from tests.embedding_fakes import ToyMultilingualEmbedder
from tests.fakes import FakeLLMProvider
from tests.judge_fakes import PointingLLM
from tests.test_scoring_service import AS_OF, cv_of, toy_matcher

pytestmark = pytest.mark.anyio

NORMALIZER = HybridSkillNormalizer(SkillDictionary.bundled())
BROAD = "Görüntü tabanlı yapay zeka sistemleri"
BROAD_KEY = fold(BROAD)  # the canonical form of an unknown skill


async def prepared(job: JobPosting, cv: CV) -> tuple[Any, Any]:
    return await normalize_job_posting(job, NORMALIZER), await normalize_cv(cv, NORMALIZER)


class RecordingJudge:
    """Answers from a dict (requirement canonical -> CV skill canonical) and records the calls."""

    def __init__(self, answers: dict[str, str]) -> None:
        self._answers = answers
        self.calls: list[tuple[list[str], list[str]]] = []

    async def judge(
        self, requirements: Sequence[Skill], candidates: Sequence[Skill]
    ) -> list[Skill | None]:
        self.calls.append(
            ([item.canonical for item in requirements], [item.canonical for item in candidates])
        )
        by_name = {item.canonical: item for item in candidates}
        return [by_name.get(self._answers.get(item.canonical, "")) for item in requirements]


# CV: Python, CNN. Posting: both mandatory, the second one in broad words.
CV_WITH_CNN = cv_of(skills={"technical_skills": ["Python", "CNN"]})
JOB_BROAD = JobPosting(mandatory_skills=["CNN", BROAD])


async def test_without_a_judge_the_broad_requirement_stays_missing() -> None:
    result = await ScoringService(toy_matcher()).score(
        *await prepared(JOB_BROAD, CV_WITH_CNN), as_of=AS_OF
    )

    assert result.missing_critical_skills == [BROAD]
    assert result.score == 40 and result.breakdown.judge_matched == 0


async def test_with_a_judge_the_broad_requirement_is_met_by_the_specific_cv_skill() -> None:
    judge = RecordingJudge({BROAD_KEY: "cnn"})

    result = await ScoringService(toy_matcher(), judge=judge).score(
        *await prepared(JOB_BROAD, CV_WITH_CNN), as_of=AS_OF
    )

    assert result.missing_critical_skills == []
    assert result.score == 100
    assert result.breakdown.mandatory_met == 2 and result.breakdown.judge_matched == 1
    assert result.breakdown.gaps == []
    assert judge.calls == [([BROAD_KEY], ["python", "cnn"])]  # only the open one is asked


async def test_the_reported_case_end_to_end_with_a_scripted_model() -> None:
    llm = PointingLLM([(0, 1)])  # the broad one <- "CNN"
    service = ScoringService(toy_matcher(), judge=LLMRequirementJudge(llm))

    result = await service.score(*await prepared(JOB_BROAD, CV_WITH_CNN), as_of=AS_OF)

    assert result.score == 100 and result.missing_critical_skills == []
    sent = llm.calls[0][2]
    assert BROAD in sent and '"CNN"' in sent


async def test_a_single_broad_requirement_no_longer_means_zero() -> None:
    job = JobPosting(mandatory_skills=[BROAD])
    cv = cv_of(skills={"technical_skills": ["CNN"]})

    without = await ScoringService(toy_matcher()).score(*await prepared(job, cv), as_of=AS_OF)
    judged = await ScoringService(toy_matcher(), judge=RecordingJudge({BROAD_KEY: "cnn"})).score(
        *await prepared(job, cv), as_of=AS_OF
    )

    assert without.score == 0 and judged.score == 100


async def test_the_judge_is_not_asked_when_nothing_is_open() -> None:
    judge = RecordingJudge({})
    job = JobPosting(mandatory_skills=["Python"])

    result = await ScoringService(toy_matcher(), judge=judge).score(
        *await prepared(job, CV_WITH_CNN), as_of=AS_OF
    )

    assert result.score == 100 and judge.calls == []


async def test_a_judge_that_declines_changes_nothing() -> None:
    plain = await ScoringService(toy_matcher()).score(
        *await prepared(JOB_BROAD, CV_WITH_CNN), as_of=AS_OF
    )
    declined = await ScoringService(toy_matcher(), judge=RecordingJudge({})).score(
        *await prepared(JOB_BROAD, CV_WITH_CNN), as_of=AS_OF
    )

    assert declined == plain


async def test_a_failing_model_gives_the_embedding_only_score() -> None:
    plain = await ScoringService(toy_matcher()).score(
        *await prepared(JOB_BROAD, CV_WITH_CNN), as_of=AS_OF
    )
    llm = FakeLLMProvider(LLMUnavailableError("down"))

    result = await ScoringService(toy_matcher(), judge=LLMRequirementJudge(llm)).score(
        *await prepared(JOB_BROAD, CV_WITH_CNN), as_of=AS_OF
    )

    assert result == plain


async def test_a_match_the_embeddings_made_is_never_sent_to_the_judge() -> None:
    judge = RecordingJudge({})
    job = JobPosting(mandatory_skills=["Data Preprocessing", BROAD])
    cv = cv_of(skills={"technical_skills": ["Veri Ön İşleme", "CNN"]})

    await ScoringService(toy_matcher(), judge=judge).score(*await prepared(job, cv), as_of=AS_OF)

    assert judge.calls[0][0] == [BROAD_KEY]


async def test_a_judged_match_keeps_the_embedding_similarity_and_the_chosen_skill() -> None:
    judge = RecordingJudge({BROAD_KEY: "cnn"})
    job, cv = await prepared(JOB_BROAD, CV_WITH_CNN)
    matches = await toy_matcher().match([*job.mandatory_skills], cv.all_skills())
    judged = await ScoringService(toy_matcher(), judge=judge)._second_look(matches, cv.all_skills())

    assert isinstance(judged[1], RequirementMatch)
    assert judged[1].method == "judge" and judged[1].status == "matched"
    assert judged[1].candidate is not None and judged[1].candidate.original == "CNN"
    assert judged[1].similarity == matches[1].similarity
    assert judged[0] == matches[0]


def test_the_factory_adds_a_judge_only_with_a_model_and_the_setting() -> None:
    llm = FakeLLMProvider()
    embeddings = ToyMultilingualEmbedder()

    assert build_scoring_service(Settings(), embeddings, llm)._judge is not None  # type: ignore[attr-defined]
    assert build_scoring_service(Settings(), embeddings)._judge is None  # type: ignore[attr-defined]
    off = Settings(match_judge_enabled=False)
    assert build_scoring_service(off, embeddings, llm)._judge is None  # type: ignore[attr-defined]


def test_the_factory_gives_the_formula_the_threshold_of_the_matcher() -> None:
    engine = build_scoring_service(
        Settings(semantic_match_threshold=0.9, partial_credit_floor=0.7, partial_credit_max=0.4),
        ToyMultilingualEmbedder(),
    )
    config = engine._config  # type: ignore[attr-defined]

    assert (config.match_threshold, config.partial_credit_floor, config.partial_credit_max) == (
        0.9,
        0.7,
        0.4,
    )


@pytest.mark.parametrize("threshold", [0.0, 0.5, 0.65])
def test_a_threshold_at_or_under_the_floor_switches_partial_credit_off(threshold: float) -> None:
    engine = build_scoring_service(
        Settings(semantic_match_threshold=threshold), ToyMultilingualEmbedder()
    )

    assert engine._config.partial_credit_max == 0.0  # type: ignore[attr-defined]


class FixedMatcher:
    """Reports one open requirement whose closest CV skill is *not* the one the judge picks."""

    async def match(
        self,
        requirements: Sequence[Skill],
        candidates: Sequence[Skill],
        *,
        threshold: float | None = None,
    ) -> list[RequirementMatch]:
        return [
            RequirementMatch(
                requirement=requirement,
                candidate=candidates[0],
                similarity=0.7,
                status="missing",
                method="semantic",
            )
            for requirement in requirements
        ]


async def test_the_judged_match_names_the_skill_the_judge_chose_not_the_closest_one() -> None:
    job, cv = await prepared(JobPosting(mandatory_skills=[BROAD]), CV_WITH_CNN)  # CV: python, cnn
    judge = RecordingJudge({BROAD_KEY: "cnn"})
    service = ScoringService(FixedMatcher(), judge=judge)

    matches = await FixedMatcher().match(job.mandatory_skills, cv.all_skills())
    judged = await service._second_look(matches, cv.all_skills())

    assert matches[0].candidate is not None and matches[0].candidate.canonical == "python"
    assert judged[0].candidate is not None and judged[0].candidate.canonical == "cnn"
    assert judged[0].similarity == 0.7 and judged[0].method == "judge"


def test_the_factory_passes_the_limits_of_the_settings_to_the_judge() -> None:
    settings = Settings(match_judge_max_requirements=7, match_judge_max_skills=9)

    judge = build_scoring_service(settings, ToyMultilingualEmbedder(), FakeLLMProvider())._judge  # type: ignore[attr-defined]

    assert (judge._max_requirements, judge._max_skills) == (7, 9)
