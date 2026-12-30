"""A letter names a skill only in words the validator can trace to the CV (fictional data).

Scoring may meet a requirement by meaning ("İş Süreçleri Modelleme" by "Süreç analizi"). The
posting's wording is then not in the CV, and the validator rightly refuses it in a sentence. The
letter must not be built on such wording: neither the brief of the model nor the template letter.
"""

import pytest

from app.core.phrasing import Language
from app.schemas.cover_letter import CoverLetterResult
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.services.cover_letter import CoverLetterService, fallback_paragraphs
from app.services.cover_letter.context import mask_target
from app.services.hallucination import build_hallucination_validator
from tests.cover_letter_samples import (
    CV_,
    JOB,
    SCORING,
    ScriptedLetters,
    brief,
    draft,
    with_paragraph,
)
from tests.optimization_samples import sample_cv
from tests.test_decision_engine import scoring_result

pytestmark = pytest.mark.anyio

VALIDATOR = build_hallucination_validator()
ALL_MET = scoring_result(100, (), ())
TITLE = "İŞ ANALİSTİ (BUSINESS ANALYST)"
COMPANY = "Deniz Örnek Holding A.Ş."


def candidate(title: str, company: str, skills: list[str], bullet: str) -> CV:
    cv = sample_cv(summary=None, projects=[])
    position = cv.work_experience[0]
    position.job_title, position.company, position.bullet_points = title, company, [bullet]
    cv.work_experience = [position]
    cv.skills.technical_skills, cv.skills.soft_skills, cv.skills.categories = skills, [], []
    return cv


TURKISH = candidate(
    "Veri Uzmanı",
    "Örnek Lojistik",
    ["Excel", "SQL", "Süreç analizi"],
    "Operasyon verilerini SQL ile raporladım.",
)
ENGLISH = candidate(
    "DevOps Lead",
    "ACME.io Labs",
    ["Excel", "SQL", "Process analysis"],
    "Reported operations data with SQL.",
)


async def letter_for(
    cv: CV, skills: list[str], language: Language, company: str = COMPANY, title: str = TITLE
) -> tuple[CoverLetterResult, ScriptedLetters]:
    """The result when every draft of the model invents something."""
    invented = with_paragraph(draft(), "value_proposition", "I operated Zorbify for years.")
    scripted = ScriptedLetters(invented, repeat_last=True)
    result = await CoverLetterService(scripted, VALIDATOR, max_retries=0).write(
        cv,
        JobPosting(job_title=title, mandatory_skills=skills),
        ALL_MET,
        company_name=company,
        language=language,
    )
    return result, scripted


@pytest.mark.parametrize("language", ["tr", "en"])
@pytest.mark.parametrize("cv", [TURKISH, ENGLISH], ids=["turkish_cv", "english_cv"])
@pytest.mark.parametrize(
    ("skills", "named", "absent"),
    [
        (["SQL", "Gereksinim Toplama"], ["SQL"], ["Gereksinim"]),
        (["Business Process Modelling", "Excel"], ["Excel"], ["Modelling"]),
        (["İleri Seviye SQL Sorgulama"], ["SQL"], ["Seviye", "Sorgulama"]),
        (["sql", "EXCEL"], ["sql", "EXCEL"], []),
        (["Microsoft Excel", "MS Office"], ["Excel"], ["Office"]),
        (["Gereksinim Toplama", "iş zekası"], [], ["Gereksinim", "zekası"]),
    ],
)
async def test_the_template_letter_names_only_traceable_skills_and_is_returned(
    cv: CV, language: Language, skills: list[str], named: list[str], absent: list[str]
) -> None:
    result, scripted = await letter_for(cv, skills, language)

    assert result.status == "fallback" and result.letter is not None
    body = " ".join(result.letter.paragraphs)
    assert TITLE in body and COMPANY in body
    assert all(word in body for word in named)
    assert not any(word in body for word in absent)
    # The model is not told to use what the validator would refuse.
    offered = " ".join(scripted.briefs[0].strongest_skills)
    assert not any(word in offered for word in absent)


async def test_untraceable_skills_do_not_use_up_the_places_of_traceable_ones() -> None:
    skills = [f"Yöntem{n} Tasarlama" for n in range(6)] + ["SQL", "Excel"]

    _, scripted = await letter_for(TURKISH, skills, "tr")

    assert scripted.briefs[0].strongest_skills == ["SQL", "Excel"]


async def test_a_confirmed_skill_is_not_a_wording_the_letter_may_fall_back_to() -> None:
    cv = TURKISH.model_copy(deep=True)
    cv.skills.technical_skills = [*cv.skills.technical_skills, "Tableau"]
    cv.skills.user_attested = ["Tableau"]

    result, scripted = await letter_for(cv, ["İleri Tableau Tasarlama", "SQL"], "tr")

    assert scripted.briefs[0].strongest_skills == ["SQL"]
    assert result.letter is not None and "Tableau" not in result.letter.content


async def test_an_employer_that_contains_the_company_name_does_not_block_the_template() -> None:
    cv = candidate("Veri Uzmanı", "SuperNova", ["SQL"], "SQL ile raporladım.")

    result, _ = await letter_for(cv, ["SQL"], "tr", company="Nova")

    assert result.status == "fallback" and result.letter is not None


def test_the_target_is_masked_only_from_the_start_of_a_word() -> None:
    target = brief(company_name="Nova", job_title="Analist")

    assert mask_target("SuperNova, Nova'da Analistlik", target) == (
        "SuperNova, the company'da the rolelik"
    )


@pytest.mark.parametrize("language", ["tr", "en"])
async def test_an_invented_skill_in_the_template_is_still_refused(language: Language) -> None:
    service = CoverLetterService(ScriptedLetters(), VALIDATOR, max_retries=0)
    target = brief(language=language, strongest_skills=["Python", "Zorbify", "Kafka"])

    found = await service._fabrications(CV_, fallback_paragraphs(CV_, target), target)

    assert {(item.kind, item.value) for item in found} == {("term", "Zorbify"), ("tool", "Kafka")}


async def test_part_of_the_job_title_is_blocked_and_the_retry_is_told_to_write_it_in_full() -> None:
    title = "İş Analisti (Business Analyst)"
    good = draft(title=title)
    shortened = with_paragraph(good, "hook", good.hook + " The Business Analyst role suits me.")
    scripted = ScriptedLetters(shortened, good)

    result = await CoverLetterService(scripted, VALIDATOR, max_retries=1).write(
        CV_,
        JOB.model_copy(update={"job_title": title}),
        SCORING,
        company_name="Acme Corp",
        language="en",
    )

    assert (result.status, result.attempts) == ("generated", 2)
    joined = " ".join(scripted.feedback[1])
    assert "you hallucinated the term 'Analyst'" in joined
    assert f"write the job title only in full, exactly '{title}'" in joined


async def test_an_invention_unrelated_to_the_title_gets_no_title_hint() -> None:
    poisoned = with_paragraph(
        draft(), "value_proposition", draft().value_proposition + " I used Zorbify."
    )
    scripted = ScriptedLetters(poisoned, draft())

    await CoverLetterService(scripted, VALIDATOR, max_retries=1).write(
        CV_, JOB, SCORING, company_name="Acme Corp", language="en"
    )

    assert len(scripted.feedback[1]) == 1


async def test_a_skill_met_by_meaning_is_named_by_the_skill_of_the_cv() -> None:
    """The requirement was met by "Excel", so the letter may build on that."""
    invented = "Tahminleme modelleri kurma"
    met_by = {"Rapor otomasyonu geliştirme": "Excel", invented: "Zorbify"}
    scripted = ScriptedLetters(draft(), repeat_last=True)

    await CoverLetterService(scripted, VALIDATOR, max_retries=0).write(
        TURKISH,
        JobPosting(job_title="Uzman", mandatory_skills=list(met_by)),
        ALL_MET.with_met_by(met_by),
        company_name=COMPANY,
        language="tr",
    )

    assert scripted.briefs[0].strongest_skills == ["Excel"]  # never one the CV does not write


def test_what_met_a_requirement_never_leaves_the_server() -> None:
    result = ALL_MET.with_met_by({"a": "b"})
    assert "met_by" not in result.model_dump() and "met_by" not in result.model_dump_json()
