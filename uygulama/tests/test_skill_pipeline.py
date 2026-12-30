"""Skill normalization in the parsing pipeline: one batch per document, the document untouched."""

from collections.abc import Sequence
from typing import Any

import pytest

from app.core.config import Settings
from app.core.cv import CVNotACVError
from app.core.job_posting import JobPostingNotAJobPostingError
from app.core.skills import NormalizedCVParser, NormalizedJobPostingParser
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.job_posting_extraction import JobPostingExtraction
from app.schemas.normalized import NormalizedCV, NormalizedJobPosting
from app.schemas.skill import Skill
from app.schemas.skill_normalization import SkillMatchBatch
from app.services.skills import (
    HybridSkillNormalizer,
    NormalizingCVParser,
    NormalizingJobPostingParser,
    SkillDictionary,
    build_normalizing_cv_parser,
    build_normalizing_job_posting_parser,
    build_skill_normalizer,
    dedupe_by_canonical,
    normalize_cv,
    normalize_job_posting,
)
from tests.cv_samples import MIXED_LANGUAGE_CV_TEXT, extraction_answer, mixed_language_cv_payload
from tests.fakes import FakeLLMProvider
from tests.job_samples import posting_answer

pytestmark = pytest.mark.anyio

DICTIONARY = SkillDictionary.bundled()
NO_MATCH: dict[str, Any] = {"matches": []}


class CountingNormalizer:
    """Wraps a normalizer and records every batch it is given."""

    def __init__(self, inner: HybridSkillNormalizer) -> None:
        self._inner = inner
        self.calls: list[list[str]] = []

    async def normalize(self, skills: Sequence[str]) -> list[Skill]:
        self.calls.append(list(skills))
        return await self._inner.normalize(skills)


def counting(llm: FakeLLMProvider | None = None) -> CountingNormalizer:
    return CountingNormalizer(HybridSkillNormalizer(DICTIONARY, llm))


def cv_with(technical: list[str], soft: list[str]) -> CV:
    return CV.model_validate({"skills": {"technical_skills": technical, "soft_skills": soft}})


def canonical(skills: list[Skill]) -> list[str]:
    return [skill.canonical for skill in skills]


def original(skills: list[Skill]) -> list[str]:
    return [skill.original for skill in skills]


# === dedupe =====================================================================================


def test_the_first_wording_of_each_canonical_form_is_kept() -> None:
    skills = [
        Skill(original="JS", canonical="javascript", resolution="dictionary"),
        Skill(original="Python", canonical="python", resolution="dictionary"),
        Skill(original="Javascript", canonical="javascript", resolution="dictionary"),
    ]

    assert original(dedupe_by_canonical(skills)) == ["JS", "Python"]


def test_forms_that_are_already_taken_are_left_out() -> None:
    skills = [
        Skill(original="JS", canonical="javascript", resolution="dictionary"),
        Skill(original="AWS", canonical="aws", resolution="dictionary"),
    ]

    assert original(dedupe_by_canonical(skills, taken={"javascript"})) == ["AWS"]


# === a CV =======================================================================================


async def test_cv_skills_are_normalized_and_each_canonical_form_appears_once() -> None:
    cv = cv_with(
        ["JS", "Javascript", "K8s", "Python", "Acme Tool", "Java Script"],
        ["Takım Çalışması", "Teamwork", "Foo Quality"],
    )

    result = await normalize_cv(cv, counting().__class__(HybridSkillNormalizer(DICTIONARY)))

    assert canonical(result.technical_skills) == ["javascript", "kubernetes", "python", "acme tool"]
    assert original(result.technical_skills) == ["JS", "K8s", "Python", "Acme Tool"]
    assert canonical(result.soft_skills) == ["teamwork", "foo quality"]
    assert original(result.soft_skills) == ["Takım Çalışması", "Foo Quality"]


async def test_the_parsed_cv_is_returned_untouched() -> None:
    cv = cv_with(["JS", "K8s"], ["Teamwork"])

    result = await normalize_cv(cv, counting())

    assert result.cv is cv
    assert result.cv.skills.technical_skills == ["JS", "K8s"]  # the original wording stays


async def test_all_skills_of_a_cv_go_to_the_normalizer_in_one_batch() -> None:
    spy = counting()

    await normalize_cv(cv_with(["JS", "Python"], ["Teamwork"]), spy)

    assert spy.calls == [["JS", "Python", "Teamwork"]]


async def test_unknown_skills_of_both_lists_cost_one_model_request() -> None:
    fake = FakeLLMProvider(NO_MATCH)

    await normalize_cv(cv_with(["Acme Tool", "JS"], ["Foo Quality"]), counting(fake))

    assert len(fake.calls) == 1


async def test_a_cv_without_skills_gives_empty_lists() -> None:
    result = await normalize_cv(CV(), counting())

    assert isinstance(result, NormalizedCV)
    assert result.technical_skills == [] and result.soft_skills == []


# === a job posting ==============================================================================


async def test_posting_skills_keep_the_employers_wording_next_to_the_canonical_form() -> None:
    posting = JobPosting(mandatory_skills=["K8s", "JS"], preferred_skills=["Amazon Web Services"])

    result = await normalize_job_posting(posting, counting())

    assert original(result.mandatory_skills) == ["K8s", "JS"]  # for the optimization step
    assert canonical(result.mandatory_skills) == ["kubernetes", "javascript"]
    assert original(result.preferred_skills) == ["Amazon Web Services"]
    assert canonical(result.preferred_skills) == ["aws"]


async def test_a_skill_written_in_different_words_in_two_lists_stays_mandatory_only() -> None:
    posting = JobPosting(
        mandatory_skills=["JS", "SQL"],
        preferred_skills=["Javascript", "AWS", "Amazon Web Services", "Docker"],
        soft_skills=["Teamwork", "Takım çalışması", "Liderlik"],
    )

    result = await normalize_job_posting(posting, counting())

    assert canonical(result.mandatory_skills) == ["javascript", "sql"]
    assert canonical(result.preferred_skills) == ["aws", "docker"]  # not javascript again; aws once
    assert canonical(result.soft_skills) == ["teamwork", "leadership"]


async def test_the_posting_is_returned_untouched_and_all_lists_go_in_one_batch() -> None:
    posting = JobPosting(
        mandatory_skills=["JS"], preferred_skills=["AWS"], soft_skills=["Teamwork"]
    )
    spy = counting()

    result = await normalize_job_posting(posting, spy)

    assert result.posting is posting
    assert spy.calls == [["JS", "AWS", "Teamwork"]]


async def test_unknown_posting_skills_cost_one_model_request() -> None:
    fake = FakeLLMProvider(NO_MATCH)
    posting = JobPosting(
        mandatory_skills=["Acme Tool"], preferred_skills=["Foo Quality"], soft_skills=["Bar Spirit"]
    )

    result = await normalize_job_posting(posting, counting(fake))

    assert len(fake.calls) == 1
    assert canonical(result.mandatory_skills) == ["acme tool"]


async def test_an_empty_posting_gives_empty_lists_and_no_model_request() -> None:
    fake = FakeLLMProvider()

    result = await normalize_job_posting(JobPosting(), counting(fake))

    assert isinstance(result, NormalizedJobPosting)
    assert result.mandatory_skills == result.preferred_skills == result.soft_skills == []
    assert fake.calls == []


# === the wrappers ===============================================================================


class StubCVParser:
    def __init__(self, cv: CV | Exception) -> None:
        self._cv = cv
        self.texts: list[str] = []

    async def parse(self, text: str) -> CV:
        self.texts.append(text)
        if isinstance(self._cv, Exception):
            raise self._cv
        return self._cv


class StubJobParser:
    def __init__(self, posting: JobPosting | Exception) -> None:
        self._posting = posting

    async def parse(self, text: str) -> JobPosting:
        if isinstance(self._posting, Exception):
            raise self._posting
        return self._posting


async def test_the_normalizing_cv_parser_parses_then_normalizes() -> None:
    cv = cv_with(["K8s"], ["Teamwork"])
    stub = StubCVParser(cv)
    parser = NormalizingCVParser(stub, counting())

    result = await parser.parse("cv text")

    assert stub.texts == ["cv text"]
    assert result.cv is cv and canonical(result.technical_skills) == ["kubernetes"]
    assert isinstance(parser, NormalizedCVParser)


async def test_the_normalizing_job_posting_parser_parses_then_normalizes() -> None:
    posting = JobPosting(mandatory_skills=["K8s"])
    parser = NormalizingJobPostingParser(StubJobParser(posting), counting())

    result = await parser.parse("posting text")

    assert result.posting is posting and canonical(result.mandatory_skills) == ["kubernetes"]
    assert isinstance(parser, NormalizedJobPostingParser)


async def test_a_parse_error_passes_through_and_nothing_is_normalized() -> None:
    spy = counting()

    with pytest.raises(CVNotACVError):
        await NormalizingCVParser(StubCVParser(CVNotACVError("no")), spy).parse("x")
    with pytest.raises(JobPostingNotAJobPostingError):
        await NormalizingJobPostingParser(
            StubJobParser(JobPostingNotAJobPostingError("no")), spy
        ).parse("x")

    assert spy.calls == []


# === the factories ==============================================================================


async def test_the_model_is_used_when_the_setting_is_on(settings: Settings) -> None:
    fake = FakeLLMProvider(NO_MATCH)
    normalizer = build_skill_normalizer(settings, fake)

    await normalizer.normalize(["Acme Tool"])

    assert len(fake.calls) == 1


async def test_the_model_is_never_used_when_the_setting_is_off(settings: Settings) -> None:
    fake = FakeLLMProvider()
    off = settings.model_copy(update={"skill_llm_fallback_enabled": False})

    [skill] = await build_skill_normalizer(off, fake).normalize(["Acme Tool"])

    assert fake.calls == [] and skill.resolution == "unchanged"


async def test_the_configured_batch_limit_is_applied(settings: Settings) -> None:
    fake = FakeLLMProvider(NO_MATCH)
    limited = settings.model_copy(update={"skill_llm_max_terms": 1})

    await build_skill_normalizer(limited, fake).normalize(["Acme Tool", "Foo Quality"])

    assert fake.calls[0][2].count('"id"') == 1


async def test_the_job_posting_pipeline_parses_first_and_normalizes_second(
    settings: Settings,
) -> None:
    text = "Requirements: Python, Acme Tool, teamwork. At least 3 years of experience."
    fake = FakeLLMProvider(
        posting_answer(mandatory=["Python", "Acme Tool"], soft=["Teamwork"], years=3), NO_MATCH
    )

    result = await build_normalizing_job_posting_parser(settings, fake).parse(text)

    assert [call[3] for call in fake.calls] == [JobPostingExtraction, SkillMatchBatch]
    assert original(result.mandatory_skills) == ["Python", "Acme Tool"]
    assert canonical(result.mandatory_skills) == ["python", "acme tool"]
    assert canonical(result.soft_skills) == ["teamwork"]
    assert result.posting.minimum_years_of_experience == 3


async def test_the_cv_pipeline_makes_no_extra_request_when_the_dictionary_knows_all(
    settings: Settings,
) -> None:
    fake = FakeLLMProvider(extraction_answer(mixed_language_cv_payload()))

    result = await build_normalizing_cv_parser(settings, fake).parse(MIXED_LANGUAGE_CV_TEXT)

    assert len(fake.calls) == 1  # only the CV parse
    assert "fastapi" in canonical(result.technical_skills)
    assert {skill.resolution for skill in result.technical_skills} == {"dictionary"}
