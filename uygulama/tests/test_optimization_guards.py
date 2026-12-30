"""Tests for the checks that hold the model to the rules: the lacking skills, numbers, structure."""

import re
from typing import Any

import pytest

from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.optimization import (
    MAX_BULLET_CHARS,
    MAX_SUMMARY_CHARS,
    OptimizedBullet,
    OptimizedCV,
)
from app.services.hallucination.text import original_text
from app.services.optimization import BUZZWORDS, check_output, forbidden_terms, usable_keywords
from app.services.optimization.guards import MAX_PROBLEMS
from app.services.skills import SkillDictionary
from app.services.skills.evidence import surface_forms
from app.services.skills.matching import contains_term, numbers_in
from tests.optimization_samples import (
    IMPROVABLE,
    MISSING_CRITICAL,
    good_answer,
    rewrite_all,
    sample_cv,
    sample_job,
    sample_payload,
)
from tests.test_decision_engine import scoring_result

DICTIONARY = SkillDictionary.bundled()


def problems(
    answer: OptimizedCV,
    cv: CV | None = None,
    job: JobPosting | None = None,
    missing: tuple[str, ...] = MISSING_CRITICAL,
    improvable: tuple[str, ...] = IMPROVABLE,
) -> list[str]:
    scoring = scoring_result(70, missing, improvable)
    return check_output(answer, cv or sample_cv(), job or sample_job(), scoring, DICTIONARY)


def reword(
    answer: OptimizedCV, position: int, bullet: int, text: str, **fields: Any
) -> OptimizedCV:
    """``answer`` with one bullet replaced."""
    data = answer.model_dump()
    data["work_experience"][position]["bullet_points"][bullet] = {
        "text": text,
        "source_bullets": [bullet],
        "keywords_used": [],
        **fields,
    }
    return OptimizedCV.model_validate(data)


def with_changes(answer: OptimizedCV, **changes: Any) -> OptimizedCV:
    return OptimizedCV.model_validate(answer.model_dump() | changes)


# === answers that follow the rules pass ===============================================


def test_a_faithful_answer_passes() -> None:
    assert problems(rewrite_all(sample_cv())) == []


def test_a_realistic_tailored_answer_passes() -> None:
    assert problems(good_answer(sample_cv())) == []


# === AC4: requirements the candidate lacks never appear ===============================


@pytest.mark.parametrize(
    "text",
    [
        "Deployed services to Kubernetes.",
        "Deployed services to kubernetes.",
        "Deployed services to KUBERNETES clusters.",
        "Deployed services to Kubernetes'te.",
        "Deployed services on k8s.",
        "Packaged services with Docker and managed K8s deployments.",
        "Wrote Terraform modules.",
    ],
)
def test_a_lacking_requirement_is_rejected_under_every_name(text: str) -> None:
    found = problems(reword(good_answer(sample_cv()), 0, 2, text))

    assert any("a requirement the candidate lacks" in item for item in found)


def test_the_problem_names_the_requirement_and_where_it_is() -> None:
    found = problems(reword(good_answer(sample_cv()), 0, 2, "Operated Kubernetes."))

    assert found == [
        "work_experience[0].bullet_points[2]: mentions 'Kubernetes', a requirement the candidate "
        "lacks; remove it and every synonym or hint of it"
    ]


def test_a_lacking_requirement_in_the_summary_is_rejected_too() -> None:
    answer = with_changes(
        good_answer(sample_cv()), summary="Backend developer with Terraform skills."
    )

    assert any(item.startswith("summary: mentions 'Terraform'") for item in problems(answer))


def test_a_look_alike_name_is_not_the_lacking_skill() -> None:
    cv = sample_cv(skills={"technical_skills": ["JavaScript"]})
    answer = reword(rewrite_all(cv), 0, 2, "Packaged services with Docker and JavaScript tooling.")

    assert problems(answer, cv, missing=("Java",), improvable=()) == []
    bad = reword(rewrite_all(cv), 0, 2, "Packaged services with Docker and Java tooling.")
    assert any("'Java'" in item for item in problems(bad, cv, missing=("Java",), improvable=()))


def test_a_skill_the_candidates_own_text_mentions_is_not_forbidden() -> None:
    payload = sample_payload()
    payload["work_experience"][0]["bullet_points"][2] = "Deployed services to Kubernetes clusters."
    cv = CV.model_validate(payload)

    assert [
        item.requirement
        for item in forbidden_terms(cv, scoring_result(70, ("Kubernetes",)), DICTIONARY)
    ] == []
    assert problems(rewrite_all(cv), cv, improvable=()) == []


def test_another_name_of_a_skill_in_the_cv_text_also_clears_it() -> None:
    payload = sample_payload()
    payload["work_experience"][0]["bullet_points"][2] = "Deployed services to k8s."
    cv = CV.model_validate(payload)

    assert forbidden_terms(cv, scoring_result(70, ("Kubernetes",)), DICTIONARY) == []


def test_forbidden_terms_carry_their_other_names() -> None:
    [kubernetes, terraform] = forbidden_terms(
        sample_cv(), scoring_result(70, ("Kubernetes",), ("Terraform",)), DICTIONARY
    )

    assert (kubernetes.kind, terraform.kind) == ("mandatory", "preferred")
    assert kubernetes.forms[0] == "Kubernetes" and "k8s" in kubernetes.forms
    assert terraform.forms == ("Terraform",)


def test_usable_keywords_are_the_job_skills_the_candidate_is_not_lacking() -> None:
    forbidden = forbidden_terms(
        sample_cv(), scoring_result(70, MISSING_CRITICAL, IMPROVABLE), DICTIONARY
    )

    assert usable_keywords(sample_job(), forbidden, DICTIONARY) == [
        "Python",
        "FastAPI",
        "PostgreSQL",
        "Docker",
    ]


def test_a_one_letter_skill_is_not_policed() -> None:
    assert contains_term("Wrote C and C++ code", "C") is False  # too short to tell from a letter


@pytest.mark.parametrize(
    ("text", "term", "expected"),
    [
        ("Used JavaScript daily", "Java", False),
        ("Used Java daily", "Java", True),
        ("Wrote C++ services", "c++", True),
        ("Wrote C++ services", "c#", False),
        ("Kubernetes'te çalıştım", "Kubernetes", True),
        ("Yapay Zeka projeleri", "yapay zeka", True),
        ("ARTIFICIAL intelligence", "Artificial Intelligence", True),
        ("Node.js backend", "node.js", True),
        ("Reactive programming", "React", False),
        ("CI/CD pipelines", "ci/cd", True),
    ],
)
def test_contains_term_matches_whole_names_only(text: str, term: str, expected: bool) -> None:
    assert contains_term(text, term) is expected


def test_surface_forms_lists_each_spelling_once() -> None:
    forms = surface_forms("K8s", DICTIONARY)

    assert forms[0] == "K8s" and "kubernetes" in forms
    assert len({form.casefold() for form in forms}) == len(forms)
    assert surface_forms("Some Proprietary Tool", DICTIONARY) == ("Some Proprietary Tool",)


# === invented numbers =================================================================


def test_a_number_the_original_does_not_contain_is_an_invented_metric() -> None:
    found = problems(
        reword(
            good_answer(sample_cv()), 0, 2, "Packaged services with Docker, cutting costs by 40%."
        )
    )

    assert len(found) == 1 and "number(s) 40" in found[0] and "never invent metrics" in found[0]


@pytest.mark.parametrize(
    "text",
    [
        "Built REST APIs in Python for 20 internal teams.",
        "Cut report time from 12 minutes to 3 minutes.",
        "Worked there since 2022.",
        "Developed APIs between 2022-09 and Present.",
    ],
)
def test_numbers_that_are_in_the_original_position_are_fine(text: str) -> None:
    assert problems(reword(good_answer(sample_cv()), 0, 0, text)) == []


@pytest.mark.parametrize(
    "text", ["Led 5 engineers.", "Over 4 years of Python.", "Since 2019 in Python."]
)
def test_other_numbers_years_and_team_sizes_are_rejected(text: str) -> None:
    assert any(
        "number(s)" in item for item in problems(reword(good_answer(sample_cv()), 0, 0, text))
    )


def test_numbers_of_another_position_cannot_be_borrowed() -> None:
    payload = sample_payload()
    payload["work_experience"][1]["bullet_points"][0] = "Maintained 7 internal APIs."
    cv = CV.model_validate(payload)

    borrowed = reword(rewrite_all(cv), 0, 0, "Built REST APIs for 7 internal teams.")
    assert any("number(s) 7" in item for item in problems(borrowed, cv))


def test_numbers_in_the_job_posting_are_not_the_candidates() -> None:
    answer = reword(
        good_answer(sample_cv()), 0, 0, "Built REST APIs in Python with 5+ years of experience."
    )

    assert any("number(s) 5" in item for item in problems(answer))


def test_numbers_are_read_with_decimal_commas_and_percent_signs() -> None:
    assert numbers_in("Cut 2,5 hours and 30% of cost in 2023") == {"2.5", "30", "2023"}
    assert numbers_in("no digits here") == set()


# === structure ========================================================================


def test_a_missing_position_is_reported() -> None:
    answer = good_answer(sample_cv())
    data = answer.model_dump()
    data["work_experience"].pop()

    found = problems(OptimizedCV.model_validate(data))

    assert len(found) == 1 and "exactly once in the original order" in found[0]


def test_positions_in_another_order_are_reported() -> None:
    data = good_answer(sample_cv()).model_dump()
    data["work_experience"][0], data["work_experience"][1] = (
        data["work_experience"][1],
        data["work_experience"][0],
    )

    assert any("original order" in item for item in problems(OptimizedCV.model_validate(data)))


def test_a_changed_company_or_title_is_reported() -> None:
    data = good_answer(sample_cv()).model_dump()
    data["work_experience"][0]["company"] = "Globex Corporation"
    data["work_experience"][1]["job_title"] = "Senior Developer"

    found = problems(OptimizedCV.model_validate(data))

    assert "work_experience[0]: company must be copied exactly from the original position" in found
    assert (
        "work_experience[1]: job_title must be copied exactly from the original position" in found
    )


def test_company_names_are_compared_without_case_or_accents() -> None:
    data = good_answer(sample_cv()).model_dump()
    data["work_experience"][0]["company"] = "GLOBEX LTD"

    assert problems(OptimizedCV.model_validate(data)) == []


def test_a_position_without_bullets_cannot_get_invented_ones() -> None:
    data = good_answer(sample_cv()).model_dump()
    data["work_experience"][2]["bullet_points"] = [
        {"text": "Supported the engineering team.", "source_bullets": [0], "keywords_used": []}
    ]

    found = problems(OptimizedCV.model_validate(data))

    assert "work_experience[2]: the original position has no bullet points; leave it empty" in found


def test_bullets_cannot_be_dropped() -> None:
    data = good_answer(sample_cv()).model_dump()
    data["work_experience"][0]["bullet_points"].pop()

    assert any(
        "original bullet point(s) [2] are not covered" in item
        for item in problems(OptimizedCV.model_validate(data))
    )
    data["work_experience"][1]["bullet_points"] = []
    assert any("must not be dropped" in item for item in problems(OptimizedCV.model_validate(data)))


def test_one_bullet_may_cover_several_originals() -> None:
    data = good_answer(sample_cv()).model_dump()
    merged = {
        "text": "Packaged services with Docker and wrote unit tests.",
        "source_bullets": [2, 1],
        "keywords_used": [],
    }
    data["work_experience"][0]["bullet_points"] = [
        data["work_experience"][0]["bullet_points"][0],
        merged,
    ]
    data["work_experience"][0]["bullet_points"][1]["source_bullets"] = [1, 2]

    assert problems(OptimizedCV.model_validate(data)) == []


def test_a_position_cannot_get_more_bullets_than_the_original() -> None:
    data = good_answer(sample_cv()).model_dump()
    data["work_experience"][0]["bullet_points"].append(
        {"text": "Supported the team.", "source_bullets": [0], "keywords_used": []}
    )

    assert any(
        "has 4 bullet points but the original has only 3" in item
        for item in problems(OptimizedCV.model_validate(data))
    )


def test_a_source_bullet_that_does_not_exist_is_reported() -> None:
    answer = reword(
        good_answer(sample_cv()), 0, 0, "Developed APIs in Python.", source_bullets=[0, 9]
    )

    assert any("source_bullets [9] do not exist" in item for item in problems(answer))


def test_a_summary_is_only_allowed_when_the_cv_has_one() -> None:
    no_summary = sample_cv(summary=None)
    answer = with_changes(good_answer(no_summary), summary="Experienced backend developer.")

    assert problems(answer, no_summary) == [
        "summary: the CV has no summary, so summary must be null"
    ]
    assert (
        problems(
            with_changes(
                good_answer(sample_cv()), summary="Backend developer building Python APIs."
            )
        )
        == []
    )


def test_a_summary_with_a_new_number_or_too_long_is_rejected() -> None:
    cv = sample_cv()

    new_number = with_changes(good_answer(cv), summary="Backend developer with 8 years of Python.")
    assert any("number(s) 8" in item for item in problems(new_number))
    long = with_changes(good_answer(cv), summary="Backend developer. " + "x" * MAX_SUMMARY_CHARS)
    assert any(f"longer than {MAX_SUMMARY_CHARS} characters" in item for item in problems(long))


# === keywords_used ====================================================================


def test_keywords_used_must_really_be_in_the_text() -> None:
    answer = reword(good_answer(sample_cv()), 0, 2, "Packaged services.", keywords_used=["Docker"])

    assert problems(answer) == [
        "work_experience[0].bullet_points[2]: keywords_used lists 'Docker', "
        "which is not in the text"
    ]


def test_keywords_used_must_be_job_keywords() -> None:
    answer = reword(
        good_answer(sample_cv()),
        0,
        2,
        "Packaged services with Docker and pytest.",
        keywords_used=["pytest"],
    )

    assert any("'pytest', which is not a job keyword" in item for item in problems(answer))


def test_a_synonym_of_a_job_keyword_counts_as_that_keyword() -> None:
    job = JobPosting(mandatory_skills=["Kubernetes", "Python"])
    cv = sample_cv(skills={"technical_skills": ["Python", "k8s"]})
    answer = reword(rewrite_all(cv), 0, 2, "Deployed services on k8s.", keywords_used=["k8s"])

    assert problems(answer, cv, job, missing=(), improvable=()) == []


# === tone =============================================================================


@pytest.mark.parametrize(
    "word", ["Spearheaded", "leveraged", "cutting-edge", "results-driven", "tutkulu"]
)
def test_buzzwords_are_rejected(word: str) -> None:
    found = problems(
        reword(good_answer(sample_cv()), 0, 2, f"{word.capitalize()} the Docker packaging.")
    )

    assert any("buzzword" in item for item in found)


def test_a_buzzword_the_candidate_already_used_is_not_rejected() -> None:
    payload = sample_payload()
    payload["work_experience"][0]["bullet_points"][2] = "Leveraged Docker to package services."
    cv = CV.model_validate(payload)

    assert problems(rewrite_all(cv), cv) == []


def test_exclamation_marks_and_overlong_bullets_are_rejected() -> None:
    shouting = problems(reword(good_answer(sample_cv()), 0, 2, "Packaged services with Docker!"))
    long = problems(
        reword(good_answer(sample_cv()), 0, 2, "Packaged services with Docker. " + "word " * 80)
    )

    assert any("exclamation mark" in item for item in shouting)
    assert any(f"longer than {MAX_BULLET_CHARS} characters" in item for item in long)


def test_the_banned_words_are_those_of_the_prompt() -> None:
    assert len(BUZZWORDS) == len(set(BUZZWORDS)) and all(
        word == word.casefold() for word in BUZZWORDS
    )


# === limits ===========================================================================


def test_the_list_of_problems_is_capped() -> None:
    data = rewrite_all(sample_cv()).model_dump()
    for position in data["work_experience"]:
        for bullet in position["bullet_points"]:
            bullet["text"] = "Leveraged Kubernetes and Terraform for 99 teams! Spearheaded it."

    found = problems(OptimizedCV.model_validate(data))

    assert len(found) == MAX_PROBLEMS


def test_original_text_has_everything_the_candidate_wrote_but_not_the_contact() -> None:
    cv = sample_cv()
    text = original_text(cv)

    assert "Built REST APIs in Python" in text and "Globex Ltd" in text and "Teamwork" in text
    assert not re.search(r"@", text)
    for value in sample_payload()["contact"].values():
        if isinstance(value, str) and value and not value.startswith("http"):
            assert value not in text


def test_a_bullet_object_can_be_built_for_every_checked_field() -> None:
    bullet = OptimizedBullet(text="Built APIs.", source_bullets=[0], keywords_used=["Python"])

    assert bullet.keywords_used == ["Python"]
