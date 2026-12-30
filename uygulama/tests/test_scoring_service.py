"""Tests for the scoring service: semantic matching, experience and the formula together."""

import logging
from datetime import date
from typing import Any

import pytest

from app.core.config import Settings
from app.core.llm import LLMConfigurationError, LLMUnavailableError
from app.core.scoring import NoScorableRequirementsError, ScoringEngine
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.matching import RequirementMatch
from app.schemas.normalized import NormalizedCV, NormalizedJobPosting
from app.schemas.skill import Skill
from app.services.embeddings import EmbeddingCache, EmbeddingService, SemanticMatcher
from app.services.scoring import (
    ScoringConfig,
    ScoringService,
    build_scoring_service,
    estimate_experience,
    score_matches,
)
from app.services.skills import (
    HybridSkillNormalizer,
    SkillDictionary,
    normalize_cv,
    normalize_job_posting,
)
from tests.embedding_fakes import FakeEmbeddingProvider, ToyMultilingualEmbedder

pytestmark = pytest.mark.anyio

NORMALIZER = HybridSkillNormalizer(SkillDictionary.bundled())
AS_OF = date(2026, 10, 1)


class SpyMatcher:
    """Wraps the real matcher and records every call."""

    def __init__(self, inner: SemanticMatcher) -> None:
        self._inner = inner
        self.calls: list[tuple[list[Skill], list[Skill]]] = []

    async def match(
        self, requirements: Any, candidates: Any, *, threshold: float | None = None
    ) -> list[RequirementMatch]:
        self.calls.append((list(requirements), list(candidates)))
        return await self._inner.match(requirements, candidates, threshold=threshold)


def toy_matcher(provider: Any = None) -> SemanticMatcher:
    service = EmbeddingService(provider or ToyMultilingualEmbedder(), EmbeddingCache(1000))
    return SemanticMatcher(service, threshold=0.85)


def cv_of(**fields: Any) -> CV:
    return CV.model_validate(fields)


JOB_ANYONE = {
    "company": "Acme Corp",
    "job_title": "Developer",
    "start_date": "2020-01",
    "end_date": "2024-01",
}


async def normalized(job: JobPosting, cv: CV) -> tuple[NormalizedJobPosting, NormalizedCV]:
    return await normalize_job_posting(job, NORMALIZER), await normalize_cv(cv, NORMALIZER)


# === the whole chain ==================================================================


async def test_a_turkish_cv_meets_an_english_posting_through_semantic_matching() -> None:
    job = JobPosting(
        mandatory_skills=["Data Preprocessing", "Python"],
        preferred_skills=["Acme Tool"],
        minimum_years_of_experience=2,
    )
    cv = cv_of(
        skills={"technical_skills": ["Veri Ön İşleme", "Python"]}, work_experience=[JOB_ANYONE]
    )

    result = await ScoringService(toy_matcher()).score(*await normalized(job, cv), as_of=AS_OF)

    assert result.score == 80  # both mandatory skills met, the preferred one is not
    assert result.missing_critical_skills == [] and result.improvable_points == ["Acme Tool"]
    assert result.breakdown.mandatory_met == 2 and result.breakdown.preferred_met == 0


async def test_the_missing_lists_use_the_employers_wording() -> None:
    job = JobPosting(mandatory_skills=["K8s", "Python"], preferred_skills=["Amazon Web Services"])
    cv = cv_of(skills={"technical_skills": ["Python"]})

    result = await ScoringService(toy_matcher()).score(*await normalized(job, cv), as_of=AS_OF)

    assert result.missing_critical_skills == ["K8s"]  # not "kubernetes"
    assert result.improvable_points == ["Amazon Web Services"]


async def test_languages_and_project_technologies_count_as_evidence() -> None:
    job = JobPosting(mandatory_skills=["Docker"], preferred_skills=["English"])
    cv = cv_of(
        skills={"technical_skills": ["Python"]},
        languages=[{"name": "İngilizce", "proficiency": "İleri"}],
        projects=[{"name": "Shop", "technologies": ["Docker"]}],
    )

    result = await ScoringService(toy_matcher()).score(*await normalized(job, cv), as_of=AS_OF)

    assert (
        result.score == 100
        and result.missing_critical_skills == []
        and result.improvable_points == []
    )


async def test_a_near_miss_is_reported_as_the_closest_item_but_does_not_count() -> None:
    provider = FakeEmbeddingProvider({"alpha topic": [1.0, 0.0], "beta topic": [0.6, 0.8]})
    job = JobPosting(mandatory_skills=["alpha topic"])
    cv = cv_of(skills={"technical_skills": ["beta topic"]})

    result = await ScoringService(toy_matcher(provider)).score(
        *await normalized(job, cv), as_of=AS_OF
    )

    assert result.score == 0 and result.missing_critical_skills == ["alpha topic"]
    [gap] = result.breakdown.gaps
    assert (gap.closest, gap.similarity) == ("beta topic", 0.6)


async def test_the_result_is_the_formula_applied_to_the_matches() -> None:
    job = JobPosting(
        mandatory_skills=["Python", "Kubernetes"],
        preferred_skills=["Redis", "AWS"],
        minimum_years_of_experience=3,
    )
    cv = cv_of(skills={"technical_skills": ["Python", "AWS"]}, work_experience=[JOB_ANYONE])
    normalized_job, normalized_cv = await normalized(job, cv)
    matcher = toy_matcher()

    result = await ScoringService(matcher).score(normalized_job, normalized_cv, as_of=AS_OF)

    matches = await matcher.match(
        [*normalized_job.mandatory_skills, *normalized_job.preferred_skills],
        normalized_cv.all_skills(),
    )
    direct = score_matches(
        matches[:2],
        matches[2:],
        required_years=3,
        experience=estimate_experience(cv, AS_OF),
        language="tr",
    )
    assert result.model_dump() == direct.model_dump()
    assert result.met_by["Python"] == "Python" and "Kubernetes" not in result.met_by


# === one batch ========================================================================


async def test_mandatory_and_preferred_requirements_are_matched_in_one_call() -> None:
    spy = SpyMatcher(toy_matcher())
    job = JobPosting(mandatory_skills=["Python", "Kubernetes"], preferred_skills=["Redis"])
    cv = cv_of(
        skills={"technical_skills": ["Python"], "soft_skills": ["Teamwork"]},
        languages=[{"name": "Türkçe"}],
    )

    await ScoringService(spy).score(*await normalized(job, cv), as_of=AS_OF)

    [(requirements, candidates)] = spy.calls
    assert [skill.canonical for skill in requirements] == ["python", "kubernetes", "redis"]
    assert [skill.canonical for skill in candidates] == ["python", "teamwork", "turkish"]


# === experience and the date ==========================================================


async def test_present_in_the_cv_means_the_date_given_to_the_service() -> None:
    job = JobPosting(mandatory_skills=["Python"], minimum_years_of_experience=2)
    cv = cv_of(
        skills={"technical_skills": ["Python"]},
        work_experience=[{**JOB_ANYONE, "start_date": "2025-01", "end_date": "Present"}],
    )
    normalized_pair = await normalized(job, cv)
    service = ScoringService(toy_matcher())

    one_year = await service.score(*normalized_pair, as_of=date(2026, 1, 1))
    two_years = await service.score(*normalized_pair, as_of=date(2027, 1, 1))

    assert one_year.score == 73 and one_year.breakdown.experience.found_years == 1.0
    assert two_years.score == 100


async def test_without_a_given_date_the_services_own_clock_is_used() -> None:
    job = JobPosting(mandatory_skills=["Python"], minimum_years_of_experience=2)
    cv = cv_of(
        skills={"technical_skills": ["Python"]},
        work_experience=[{**JOB_ANYONE, "start_date": "2025-01", "end_date": "Present"}],
    )
    service = ScoringService(toy_matcher(), today=lambda: date(2027, 1, 1))

    assert (await service.score(*await normalized(job, cv))).score == 100


async def test_experience_that_cannot_be_checked_does_not_lower_the_score() -> None:
    job = JobPosting(mandatory_skills=["Python"], minimum_years_of_experience=5)
    cv = cv_of(
        skills={"technical_skills": ["Python"]},
        work_experience=[{"company": "Acme", "job_title": "Dev"}],
    )

    result = await ScoringService(toy_matcher()).score(*await normalized(job, cv), as_of=AS_OF)

    assert result.score == 100 and not result.breakdown.experience.verified


# === language, configuration ==========================================================


async def test_the_language_changes_the_rationale_but_never_the_score() -> None:
    job = JobPosting(mandatory_skills=["Python", "Kubernetes"])
    cv = cv_of(skills={"technical_skills": ["Python"]})
    pair = await normalized(job, cv)
    service = ScoringService(toy_matcher())

    turkish = await service.score(*pair, as_of=AS_OF)  # the default
    english = await service.score(*pair, language="en", as_of=AS_OF)

    assert turkish.score == english.score
    assert turkish.rationale.startswith("Skor %") and english.rationale.startswith("Score is ")


async def test_the_configuration_of_the_formula_is_applied() -> None:
    job = JobPosting(
        mandatory_skills=["Python", "Kubernetes", "Docker", "Git", "SQL"],
        preferred_skills=["Redis"],
    )
    cv = cv_of(skills={"technical_skills": ["Python", "Docker", "Git", "SQL", "Redis"]})
    pair = await normalized(job, cv)

    standard = await ScoringService(toy_matcher()).score(*pair, as_of=AS_OF)
    gentle = await ScoringService(toy_matcher(), config=ScoringConfig(critical_penalty=0.0)).score(
        *pair, as_of=AS_OF
    )

    assert (standard.score, gentle.score) == (74, 79)  # without the penalty the ceiling still holds
    assert gentle.breakdown.skill_score == 84.0 and gentle.breakdown.ceiling_applied


# === what it refuses ==================================================================


async def test_a_posting_without_scorable_skills_is_refused_before_any_matching() -> None:
    spy = SpyMatcher(toy_matcher())
    job = JobPosting(soft_skills=["Teamwork"], minimum_years_of_experience=2)

    with pytest.raises(NoScorableRequirementsError):
        await ScoringService(spy).score(*await normalized(job, cv_of()), as_of=AS_OF)

    assert spy.calls == []


async def test_a_failing_embedding_provider_is_not_hidden() -> None:
    provider = FakeEmbeddingProvider(error=LLMUnavailableError("down"))
    job = JobPosting(mandatory_skills=["Acme Tool"])
    cv = cv_of(skills={"technical_skills": ["Zeta Tool"]})

    with pytest.raises(LLMUnavailableError):
        await ScoringService(toy_matcher(provider)).score(*await normalized(job, cv), as_of=AS_OF)


# === structure, privacy ===============================================================


async def test_the_service_satisfies_the_interface() -> None:
    assert isinstance(ScoringService(toy_matcher()), ScoringEngine)


async def test_the_service_is_built_from_the_settings(settings: Settings) -> None:
    engine = build_scoring_service(settings, ToyMultilingualEmbedder())
    job = JobPosting(mandatory_skills=["Data Preprocessing"])
    cv = cv_of(skills={"technical_skills": ["Veri Ön İşleme"]})

    result = await engine.score(*await normalized(job, cv), as_of=AS_OF)

    assert isinstance(engine, ScoringEngine) and result.score == 100


def test_without_an_api_key_and_a_provider_the_service_cannot_be_built(settings: Settings) -> None:
    with pytest.raises(LLMConfigurationError, match="OPENAI_API_KEY"):
        build_scoring_service(settings)


async def test_skill_names_are_never_logged(
    caplog: pytest.LogCaptureFixture, log_stream: Any
) -> None:
    secret = "secret skill name 7431"
    job = JobPosting(mandatory_skills=[secret, "Python"], preferred_skills=["Redis"])
    cv = cv_of(skills={"technical_skills": ["Python"]})

    with caplog.at_level(logging.DEBUG):
        await ScoringService(toy_matcher()).score(*await normalized(job, cv), as_of=AS_OF)

    output = log_stream.getvalue() + caplog.text
    assert "scored score=" in output and "mandatory=1/2 preferred=0/1 critical_missing=1" in output
    assert "secret" not in output and "redis" not in output.lower()
