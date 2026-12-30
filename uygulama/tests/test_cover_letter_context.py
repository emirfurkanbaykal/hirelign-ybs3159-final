"""Tests for the brief, the company name, the strongest skills, masking and the templates."""

import pytest

from app.schemas.job_posting import JobPosting
from app.services.cover_letter import (
    assemble,
    build_brief,
    fallback_paragraphs,
    normalize_company,
    strongest_skills,
)
from app.services.cover_letter.context import MAX_STRONGEST_SKILLS, mask_target
from app.services.cover_letter.template import closing, salutation
from app.services.skills import SkillDictionary
from tests.cover_letter_samples import CV_, JOB, SCORING, STRONGEST, brief, draft
from tests.optimization_samples import sample_cv
from tests.test_decision_engine import scoring_result

DICTIONARY = SkillDictionary.bundled()


# === the company name =================================================================


@pytest.mark.parametrize(
    ("given", "usable"),
    [
        ("Acme Corp", "Acme Corp"),
        ("  Acme   Corp \n", "Acme Corp"),
        ('"Acme Corp"', "Acme Corp"),
        ("Şahin & Oğul A.Ş.", "Şahin & Oğul A.Ş."),
        ("Ünal Holding", "Ünal Holding"),
    ],
)
def test_a_real_company_name_is_kept_and_tidied(given: str, usable: str) -> None:
    assert normalize_company(given) == usable


@pytest.mark.parametrize(
    "given",
    [None, "", "   ", "N/A", "n/a", "NA", "none", "null", "Unknown", "not provided", "-", "?",
     "[Company Name]", "[Insert Company Name]", "<company>", "{company}", "Company", "company name",
     "Şirket", "belirtilmemiş", "Bilinmiyor", "x" * 81, "Acme\x00\x01"[:0]],
)  # fmt: skip
def test_no_name_or_a_placeholder_means_no_company(given: str | None) -> None:
    assert normalize_company(given) is None


def test_control_characters_are_removed() -> None:
    assert normalize_company("Acme\x00 Corp\x07") == "Acme Corp"


# === the strongest skills =============================================================


def test_the_strongest_skills_are_the_matched_ones_mandatory_first_in_the_postings_words() -> None:
    assert strongest_skills(JOB, SCORING) == STRONGEST


def test_skills_the_candidate_lacks_are_never_strongest() -> None:
    scoring = scoring_result(50, ("Python", "FastAPI"), ("Docker",))

    assert strongest_skills(JOB, scoring) == ["PostgreSQL", "Kubernetes", "Terraform"]


def test_the_list_is_limited_and_without_duplicates() -> None:
    job = JobPosting(
        mandatory_skills=[f"Skill {n}" for n in range(8)], preferred_skills=["Skill 1"]
    )

    result = strongest_skills(job, scoring_result(90, (), ()))

    assert len(result) == MAX_STRONGEST_SKILLS == 5 and len(set(result)) == 5


def test_a_posting_without_skills_has_none() -> None:
    assert strongest_skills(JobPosting(), scoring_result(90, (), ())) == []


# === the brief ========================================================================


def test_the_brief_carries_what_the_letter_may_use() -> None:
    result = build_brief(CV_, JOB, SCORING, "Acme Corp", "en", DICTIONARY)

    assert (result.company_name, result.job_title, result.language) == (
        "Acme Corp",
        "Backend Engineer",
        "en",
    )
    assert result.strongest_skills == STRONGEST
    forbidden = {item.requirement: item.forms for item in result.forbidden_terms}
    assert set(forbidden) == {"Kubernetes", "Terraform"} and "k8s" in forbidden["Kubernetes"]


def test_a_lacking_skill_the_cv_text_names_is_not_forbidden() -> None:
    cv = sample_cv()
    cv.work_experience[0].bullet_points.append("Deployed services to Kubernetes clusters.")

    result = build_brief(cv, JOB, SCORING, None, "tr", DICTIONARY)

    assert [item.requirement for item in result.forbidden_terms] == ["Terraform"]


def test_a_company_that_is_no_name_gives_a_brief_without_a_company() -> None:
    assert build_brief(CV_, JOB, SCORING, "N/A", "en", DICTIONARY).company_name is None


def test_the_job_title_is_tidied_and_may_be_missing() -> None:
    spaced = JOB.model_copy(update={"job_title": "  Backend   Engineer "})

    assert build_brief(CV_, spaced, SCORING, None, "en", DICTIONARY).job_title == "Backend Engineer"
    assert (
        build_brief(
            CV_, JOB.model_copy(update={"job_title": None}), SCORING, None, "en", DICTIONARY
        ).job_title
        is None
    )


# === masking the target ===============================================================


def test_the_company_and_the_title_are_masked_in_any_case() -> None:
    text = "I apply as BACKEND engineer at acme corp, a team of Backend Engineer."

    assert mask_target(text, brief()) == "I apply as the role at the company, a team of the role."


@pytest.mark.parametrize("company", ["Şahin & Oğul A.Ş.", "Acme (Europe) Ltd.", "A+B Corp"])
def test_names_with_special_characters_are_masked_literally(company: str) -> None:
    result = mask_target(f"At {company} I would work.", brief(company_name=company))

    assert result == "At the company I would work."


def test_without_a_company_or_title_nothing_is_masked() -> None:
    text = "I would like to join your organization."

    assert mask_target(text, brief(company_name=None, job_title=None)) == text


def test_only_the_exact_strings_are_masked() -> None:
    assert mask_target("Acme and Kafka and Engineer", brief()) == "Acme and Kafka and Engineer"


# === salutation, closing, signature ===================================================


@pytest.mark.parametrize(
    ("language", "company", "expected"),
    [
        ("en", "Acme Corp", "Dear Acme Corp Hiring Team,"),
        ("en", None, "Dear Hiring Manager,"),
        ("tr", "Acme Corp", "Sayın Acme Corp İşe Alım Ekibi,"),
        ("tr", None, "Sayın İşe Alım Yetkilisi,"),
    ],
)
def test_the_salutation_uses_the_company_or_a_generic_form(
    language: str, company: str | None, expected: str
) -> None:
    assert salutation(brief(language=language, company_name=company)) == expected


def test_the_closing_follows_the_language() -> None:
    assert (closing("en"), closing("tr")) == ("Sincerely,", "Saygılarımla,")


def test_the_assembled_letter_has_a_fixed_shape() -> None:
    result = assemble(draft().paragraphs, CV_, brief(), ["Python"])

    blocks = result.content.split("\n\n")
    assert len(blocks) == 5  # salutation, three paragraphs, closing with the name
    assert blocks[0] == "Dear Acme Corp Hiring Team,"
    assert blocks[1:4] == result.paragraphs
    assert blocks[4] == "Sincerely,\nAyşe Yılmaz"
    assert (result.company_name, result.job_title, result.skills_highlighted) == (
        "Acme Corp",
        "Backend Engineer",
        ["Python"],
    )


def test_a_cv_without_a_name_gets_no_empty_signature_line() -> None:
    nameless = sample_cv()
    nameless.contact.full_name = None

    result = assemble(draft().paragraphs, nameless, brief(), [])

    assert result.signature is None and result.content.endswith("Sincerely,")


# === the fallback paragraphs ==========================================================


def test_the_fallback_is_built_from_the_given_target_and_the_cvs_facts() -> None:
    first, second, third = fallback_paragraphs(CV_, brief())

    assert "the Backend Engineer position at Acme Corp" in first
    assert "I currently work as Backend Developer at Globex Ltd" in first
    assert "Python, FastAPI, PostgreSQL and Docker" in second
    assert "Thank you for your time" in third


def test_the_fallback_without_a_company_and_a_title_is_generic_and_has_no_placeholder() -> None:
    paragraphs = fallback_paragraphs(CV_, brief(company_name=None, job_title=None))
    text = " ".join(paragraphs)

    assert "the open position at your organization" in text
    assert not any(mark in text for mark in "[]{}<>")


def test_the_fallback_says_most_recently_for_a_job_that_ended() -> None:
    past = sample_cv()
    past.work_experience[0].end_date = "2024-01"

    assert (
        "I most recently worked as Backend Developer at Globex Ltd"
        in fallback_paragraphs(past, brief())[0]
    )


def test_the_fallback_of_a_cv_without_positions_or_skills_still_reads_well() -> None:
    bare = sample_cv(work_experience=[], summary=None)

    paragraphs = fallback_paragraphs(bare, brief(strongest_skills=[]))

    assert "currently" not in paragraphs[0] and "recently" not in paragraphs[0]
    assert "several of the requirements" in paragraphs[1]


def test_the_turkish_fallback_follows_the_same_facts() -> None:
    first, second, third = fallback_paragraphs(CV_, brief(language="tr"))

    assert "Acme Corp bünyesindeki Backend Engineer pozisyonuna" in first
    assert "Globex Ltd bünyesinde Backend Developer olarak çalışıyorum" in first
    assert "Python, FastAPI, PostgreSQL ve Docker" in second and "teşekkür" in third
    generic = " ".join(
        fallback_paragraphs(CV_, brief(language="tr", company_name=None, job_title=None))
    )
    assert "Kuruluşunuzdaki açık pozisyona" in generic
