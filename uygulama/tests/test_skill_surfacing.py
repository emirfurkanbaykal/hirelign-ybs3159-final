"""Tests for surfacing: skills the candidate's own text names are added to the skills list."""

import pytest

from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.services.hallucination import build_hallucination_validator
from app.services.skills import SkillDictionary
from app.services.uplift import surface_evidenced_skills
from tests.optimization_samples import sample_cv

DICTIONARY = SkillDictionary.bundled()
ORIGINAL = (
    sample_cv()
)  # lists Python, FastAPI, PostgreSQL, Docker; its text also names pytest and SQL


def job(*mandatory: str, preferred: tuple[str, ...] = ()) -> JobPosting:
    return JobPosting(mandatory_skills=list(mandatory), preferred_skills=list(preferred))


def surface(
    posting: JobPosting, original: CV = ORIGINAL, tailored: CV | None = None
) -> tuple[CV, list[str]]:
    return surface_evidenced_skills(original, tailored or original, posting, DICTIONARY)


def test_a_requirement_the_text_names_but_the_list_lacks_is_added_in_the_employers_words() -> None:
    result, added = surface(job("Python", "PyTest"))

    assert added == ["PyTest"]
    assert result.skills.technical_skills == [*ORIGINAL.skills.technical_skills, "PyTest"]


def test_preferred_skills_are_surfaced_too_and_mandatory_come_first() -> None:
    _, added = surface(job("pytest", preferred=("SQL",)))

    assert added == ["pytest", "SQL"]


def test_a_skill_that_is_already_listed_is_not_added_again() -> None:
    result, added = surface(job("Python", "Docker", "FastAPI"))

    assert added == [] and result.skills.technical_skills == ORIGINAL.skills.technical_skills


def test_another_name_of_a_listed_skill_counts_as_listed() -> None:
    original = ORIGINAL.model_copy(deep=True)
    original.skills.technical_skills.append("k8s")

    assert surface(job("Kubernetes"), original)[1] == []


def test_skills_of_languages_and_projects_count_as_listed() -> None:
    original = ORIGINAL.model_copy(deep=True)
    original.work_experience[0].bullet_points.append("Wrote Terraform modules.")
    original.projects[0].technologies.append("Terraform")

    assert surface(job("Terraform"), original)[1] == []


def test_a_requirement_the_candidate_never_wrote_is_not_added() -> None:
    result, added = surface(job("Kubernetes", "Terraform", "Kafka"))

    assert added == [] and result == ORIGINAL


def test_a_skill_the_dictionary_does_not_know_is_not_surfaced() -> None:
    original = ORIGINAL.model_copy(deep=True)
    original.work_experience[0].bullet_points.append("Built dashboards with Zorbify Pro.")

    assert surface(job("Zorbify Pro"), original)[1] == []


def test_an_everyday_word_that_is_a_tool_needs_to_be_written_like_a_name() -> None:
    lowercase = ORIGINAL.model_copy(deep=True)
    lowercase.work_experience[0].bullet_points.append("Decided to go live early.")
    named = ORIGINAL.model_copy(deep=True)
    named.work_experience[0].bullet_points.append("Wrote Go services.")

    assert surface(job("Go"), lowercase)[1] == []
    assert surface(job("Go"), named)[1] == ["Go"]


def test_the_evidence_is_the_original_text_not_the_tailored_one() -> None:
    tailored = ORIGINAL.model_copy(deep=True)
    tailored.work_experience[0].bullet_points.append("Operated Kubernetes clusters.")

    assert surface(job("Kubernetes"), ORIGINAL, tailored)[1] == []


def test_each_skill_is_added_once_even_if_the_posting_names_it_in_two_ways() -> None:
    original = ORIGINAL.model_copy(deep=True)
    original.work_experience[0].bullet_points.append("Ran k8s clusters.")

    _, added = surface(job("K8s", "Kubernetes", preferred=("kube",)), original)

    assert added == ["K8s"]  # the first wording, once


def test_a_language_of_the_cv_counts_as_listed() -> None:
    assert [language.name for language in ORIGINAL.languages].count("English") == 1

    result, added = surface(job("English"))

    assert added == [] and result.skills.technical_skills == ORIGINAL.skills.technical_skills


def test_neither_cv_is_changed() -> None:
    before, tailored = ORIGINAL.model_dump(), ORIGINAL.model_copy(deep=True)

    result, _ = surface(job("pytest"), ORIGINAL, tailored)

    assert ORIGINAL.model_dump() == before and tailored == ORIGINAL and result is not tailored


@pytest.mark.anyio
async def test_the_hallucination_validator_accepts_the_surfaced_cv() -> None:
    result, added = surface(job("pytest", preferred=("SQL",)))

    assert added == ["pytest", "SQL"]
    await build_hallucination_validator().validate(ORIGINAL, result)
