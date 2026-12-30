"""Spoken languages: names, levels, and the check against the CV's Languages section (S8-2)."""

from datetime import date

import pytest

from app.schemas.cv import CV, Language
from app.schemas.job_posting import JobPosting, LanguageRequirement
from app.services.embeddings import EmbeddingCache, EmbeddingService, SemanticMatcher
from app.services.languages import (
    check_language,
    is_language_name,
    language_key,
    language_matches,
    level_of,
    levels_in,
)
from app.services.scoring import ScoringService
from app.services.skills import (
    HybridSkillNormalizer,
    SkillDictionary,
    normalize_cv,
    normalize_job_posting,
)
from tests.embedding_fakes import ToyMultilingualEmbedder

pytestmark = pytest.mark.anyio

NORMALIZER = HybridSkillNormalizer(SkillDictionary.bundled())


def want(name: str, level: str | None = None, *, required: bool = True) -> LanguageRequirement:
    return LanguageRequirement(name=name, level=level, required=required)


def have(name: str, proficiency: str | None = None) -> Language:
    return Language(name=name, proficiency=proficiency)


def test_an_ending_of_more_than_four_letters_is_another_word() -> None:
    assert language_key("almancayi") == "german"
    assert language_key("almancaxxxxxx") is None


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("English", "english"),
        ("İngilizce", "english"),
        ("ingilizce", "english"),
        ("Almanca", "german"),
        ("German", "german"),
        ("Almancayı", "german"),
        ("ingilizcesi", "english"),
        ("English (C1)", "english"),
        ("Türkçe", "turkish"),
        ("Fransızca", "french"),
        ("Python", None),
        ("Go", None),
        ("Java", None),
        ("Excel", None),
    ],
)
def test_the_names_of_a_language_in_both_languages(name: str, key: str | None) -> None:
    assert language_key(name) == key
    assert is_language_name(name) is (key is not None)


@pytest.mark.parametrize(
    ("text", "level"),
    [
        ("Ana dil (C2)", "C2"),
        ("Orta-üstü (B2)", "B2"),
        ("B2", "B2"),
        ("c1", "C1"),
        ("Native", "C2"),
        ("Ana dil", "C2"),
        ("Upper-intermediate", "B2"),
        ("Upper intermediate", "B2"),
        ("Orta üstü", "B2"),
        ("Intermediate", "B1"),
        ("Orta", "B1"),
        ("Fluent", "C1"),
        ("İleri", "C1"),
        ("Basic", "A2"),
        ("Temel", "A2"),
        ("Beginner", "A1"),
        ("Good", None),
        ("", None),
        (None, None),
    ],
)
def test_a_level_is_read_from_a_code_or_a_word(text: str | None, level: str | None) -> None:
    assert level_of(text) == level


def test_all_the_levels_a_text_writes_are_found() -> None:
    assert levels_in("Almanca (B2), fluent English; C1 Fransızca") == {"B2", "C1"}


# --- the check ------------------------------------------------------------------------------


def test_a_language_the_cv_does_not_list_is_absent() -> None:
    assert check_language(want("Almanca"), [have("İngilizce", "B2")]).status == "absent"


def test_without_a_required_level_listing_the_language_is_enough() -> None:
    assert check_language(want("English"), [have("İngilizce")]).status == "met"


@pytest.mark.parametrize(
    ("required", "cv_level", "status"),
    [
        ("B2", "Orta-üstü (B2)", "met"),
        ("B2", "C1", "met"),
        ("B2", "Ana dil (C2)", "met"),
        ("B2", "B1", "level_too_low"),
        ("B2", "Orta", "level_too_low"),
        ("C1", "B2", "level_too_low"),
        ("B2", None, "level_unknown"),
        ("B2", "iyi", "level_unknown"),
    ],
)
def test_the_level_of_the_cv_must_reach_the_required_level(
    required: str, cv_level: str | None, status: str
) -> None:
    assert check_language(want("Almanca", required), [have("Almanca", cv_level)]).status == status


def test_the_other_name_of_the_language_is_the_same_language() -> None:
    check = check_language(want("German", "B2"), [have("Almanca", "B2")])

    assert check.status == "met" and check.cv_level == "B2"


def test_a_level_written_in_the_name_counts() -> None:
    assert check_language(want("English", "B2"), [have("English (C1)")]).status == "met"


def test_a_language_not_in_the_table_is_compared_by_its_own_name() -> None:
    assert check_language(want("Esperanto"), [have("esperanto")]).status == "met"
    assert check_language(want("Esperanto"), [have("Latin")]).status == "absent"


# --- matches and the score ---------------------------------------------------------------


def test_every_language_requirement_gets_exactly_one_match() -> None:
    matches = language_matches(
        [want("Almanca", "B2"), want("English"), want("Japonca", required=False)],
        [have("Almanca", "B1"), have("İngilizce", "C1")],
    )

    assert [m.status for m in matches] == ["missing", "matched", "missing"]
    assert matches[0].candidate is not None and "B1" in matches[0].candidate.original
    assert matches[2].candidate is None and matches[2].method == "none"


def toy() -> SemanticMatcher:
    return SemanticMatcher(
        EmbeddingService(ToyMultilingualEmbedder(), EmbeddingCache(100)), threshold=0.85
    )


async def score(job: JobPosting, cv: CV) -> object:
    service = ScoringService(toy())
    return await service.score(
        await normalize_job_posting(job, NORMALIZER),
        await normalize_cv(cv, NORMALIZER),
        as_of=date(2026, 10, 1),
    )


def cv_with(languages: list[dict[str, str | None]]) -> CV:
    return CV.model_validate({"skills": {"technical_skills": ["Python"]}, "languages": languages})


async def test_a_required_language_at_the_required_level_is_met() -> None:
    job = JobPosting(mandatory_skills=["Python"], language_requirements=[want("Almanca", "B2")])

    result = await score(job, cv_with([{"name": "Almanca", "proficiency": "Orta-üstü (B2)"}]))

    assert result.score == 100  # type: ignore[attr-defined]
    assert result.breakdown.mandatory_total == 2 and result.breakdown.mandatory_met == 2  # type: ignore[attr-defined]


async def test_a_language_below_the_required_level_is_a_missing_requirement() -> None:
    job = JobPosting(mandatory_skills=["Python"], language_requirements=[want("Almanca", "B2")])

    result = await score(job, cv_with([{"name": "Almanca", "proficiency": "B1"}]))

    assert result.missing_critical_skills == ["Almanca (B2)"]  # type: ignore[attr-defined]
    gap = result.breakdown.gaps[0]  # type: ignore[attr-defined]
    assert gap.type == "language" and gap.closest == "Almanca (B1)"
    assert result.score < 100  # type: ignore[attr-defined]


async def test_a_preferred_language_the_cv_lacks_lowers_the_score_only_a_little() -> None:
    job = JobPosting(
        mandatory_skills=["Python"],
        language_requirements=[want("Almanca", required=False)],
    )

    result = await score(job, cv_with([]))

    assert result.improvable_points == ["Almanca"]  # type: ignore[attr-defined]
    assert result.missing_critical_skills == []  # type: ignore[attr-defined]
    assert 75 <= result.score < 100  # type: ignore[attr-defined]


async def test_a_posting_with_only_a_language_can_be_scored() -> None:
    job = JobPosting(language_requirements=[want("English")])

    result = await score(job, cv_with([{"name": "İngilizce", "proficiency": "C1"}]))

    assert result.score == 100  # type: ignore[attr-defined]


async def test_other_requirements_never_change_the_score() -> None:
    plain = JobPosting(mandatory_skills=["Python", "Kubernetes"])
    with_other = JobPosting(
        mandatory_skills=["Python", "Kubernetes"],
        other_requirements=["Bilgisayar Mühendisliği öğrencisi", "Kaggle portföyü"],
    )
    cv = cv_with([])

    assert (await score(plain, cv)).score == (await score(with_other, cv)).score  # type: ignore[attr-defined]


async def test_the_skill_score_counts_only_skills_and_languages_not_other_items() -> None:
    job = JobPosting(
        mandatory_skills=["Python"], other_requirements=["Hackathon deneyimi", "Lisans mezunu"]
    )

    result = await score(job, cv_with([]))

    assert result.breakdown.mandatory_total == 1  # type: ignore[attr-defined]
    assert result.breakdown.gaps == []  # type: ignore[attr-defined]
