"""S7-1: the CV schema v2 (references, leadership, project and position extras, skill groups).

Every name here is fictional. The new fields are all optional, so a CV in the old shape must
still validate; the parse prompt must ask for the new sections.
"""

from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.cv import (
    CV,
    LeadershipRole,
    Project,
    Reference,
    SkillCategory,
    SkillSet,
    WorkExperience,
)
from app.schemas.cv_extraction import CVExtraction
from app.services.cv.prompts import CV_EXTRACTION_SYSTEM_PROMPT, PROMPT_VERSION
from tests.cv_samples import complete_cv_payload

NEW_TOP_LEVEL = ("leadership_and_volunteering", "references")


# --- the old shape still works ------------------------------------------------------------


def test_a_cv_in_the_old_shape_validates_and_the_new_fields_are_empty() -> None:
    payload = complete_cv_payload()
    for key in NEW_TOP_LEVEL:
        payload.pop(key, None)

    cv = CV.model_validate(payload)

    assert cv.references == []
    assert cv.leadership_and_volunteering == []
    assert cv.skills.categories == []
    assert all(project.role is None for project in cv.projects)
    assert all(position.subtitle is None for position in cv.work_experience)


def test_null_lists_of_the_new_sections_mean_none() -> None:
    cv = CV.model_validate({"references": None, "leadership_and_volunteering": None})

    assert cv.references == []
    assert cv.leadership_and_volunteering == []


def test_the_new_fields_are_in_the_dump_so_a_round_trip_keeps_them() -> None:
    cv = CV.model_validate(
        {
            "references": [{"name": "Dr. Jane Doe", "email": "jane@example.com"}],
            "leadership_and_volunteering": [{"role": "Member", "organization": "Robotics Club"}],
        }
    )

    assert CV.model_validate(cv.model_dump()) == cv
    assert cv.model_dump()["references"][0]["email"] == "jane@example.com"


# --- references ----------------------------------------------------------------------------


def test_a_reference_needs_a_name() -> None:
    with pytest.raises(ValidationError):
        Reference.model_validate({"title": "Professor"})
    with pytest.raises(ValidationError):
        Reference.model_validate({"name": "   "})


def test_a_reference_keeps_what_the_cv_printed_and_nothing_else() -> None:
    reference = Reference.model_validate(
        {"name": " Dr. Jane Doe ", "organization": "Example University", "phone": ""}
    )

    assert reference.name == "Dr. Jane Doe"
    assert reference.organization == "Example University"
    assert reference.phone is None  # a blank text means "not printed"
    assert reference.email is None


def test_a_reference_refuses_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        Reference.model_validate({"name": "Dr. Jane Doe", "relationship": "supervisor"})


# --- leadership and volunteering ------------------------------------------------------------


def test_a_leadership_role_needs_an_organization_or_a_role() -> None:
    with pytest.raises(ValidationError):
        LeadershipRole.model_validate({"bullet_points": ["Organized an event."]})

    assert LeadershipRole.model_validate({"role": "Volunteer Mentor"}).organization is None
    assert LeadershipRole.model_validate({"organization": "Robotics Club"}).role is None


def test_leadership_dates_are_normalized_like_every_other_date() -> None:
    role = LeadershipRole.model_validate(
        {"role": "Member", "start_date": "2026-07", "end_date": "Present"}
    )

    assert role.start_date == "2026-07"
    assert role.end_date == "Present"


def test_leadership_bullets_drop_blank_lines() -> None:
    role = LeadershipRole.model_validate({"role": "Member", "bullet_points": ["One", "  ", "Two"]})

    assert role.bullet_points == ["One", "Two"]


# --- projects and positions ----------------------------------------------------------------


def test_a_project_keeps_its_role_supervisor_and_dates() -> None:
    project = Project.model_validate(
        {
            "name": "L-Timer",
            "role": "Data Engineer",
            "organization_or_supervisor": "Supervisor: Prof. X",
            "start_date": "2026-02",
            "end_date": "2026-09",
        }
    )

    assert project.role == "Data Engineer"
    assert project.organization_or_supervisor == "Supervisor: Prof. X"
    assert (project.start_date, project.end_date) == ("2026-02", "2026-09")


def test_a_project_with_only_a_name_is_still_valid() -> None:
    project = Project.model_validate({"name": "Bookstore analysis"})

    assert project.role is None and project.start_date is None and project.end_date is None


def test_a_position_keeps_its_subtitle() -> None:
    position = WorkExperience.model_validate(
        {"company": "Example University", "subtitle": " AI in Healthcare | Supervisor: Dr. X "}
    )

    assert position.subtitle == "AI in Healthcare | Supervisor: Dr. X"


# --- skills under headings -----------------------------------------------------------------


def test_a_group_only_holds_skills_that_are_in_the_skill_list() -> None:
    skills = SkillSet.model_validate(
        {
            "technical_skills": ["Python", "SQL"],
            "categories": [{"name": "Languages", "skills": ["Python", "SQL", "Rust"]}],
        }
    )

    assert skills.categories == [SkillCategory(name="Languages", skills=["Python", "SQL"])]


def test_the_match_between_a_group_skill_and_the_list_ignores_case() -> None:
    skills = SkillSet.model_validate(
        {"technical_skills": ["python"], "categories": [{"name": "Tools", "skills": ["PYTHON"]}]}
    )

    assert skills.categories[0].skills == ["PYTHON"]


def test_a_group_left_with_no_skills_disappears() -> None:
    skills = SkillSet.model_validate(
        {
            "technical_skills": ["Python"],
            "categories": [
                {"name": "Tools", "skills": ["Git"]},
                {"name": "Languages", "skills": ["Python"]},
            ],
        }
    )

    assert [category.name for category in skills.categories] == ["Languages"]


def test_the_order_of_the_groups_and_of_their_skills_is_kept() -> None:
    skills = SkillSet.model_validate(
        {
            "technical_skills": ["A", "B", "C", "D"],
            "categories": [
                {"name": "Second", "skills": ["D", "C"]},
                {"name": "First", "skills": ["B", "A"]},
            ],
        }
    )

    assert [(item.name, item.skills) for item in skills.categories] == [
        ("Second", ["D", "C"]),
        ("First", ["B", "A"]),
    ]


def test_taking_a_skill_out_of_the_list_takes_it_out_of_its_group_too() -> None:
    cv = CV.model_validate(
        {
            "skills": {
                "technical_skills": ["Python", "SQL"],
                "categories": [{"name": "Data", "skills": ["Python", "SQL"]}],
            }
        }
    )
    edited: dict[str, Any] = cv.model_dump()
    edited["skills"]["technical_skills"] = ["Python"]

    assert CV.model_validate(edited).skills.categories[0].skills == ["Python"]


def test_a_group_needs_a_name() -> None:
    with pytest.raises(ValidationError):
        SkillCategory.model_validate({"skills": ["Python"]})


def test_null_categories_mean_none() -> None:
    assert SkillSet.model_validate({"categories": None}).categories == []


# --- what the model answers ----------------------------------------------------------------


def _extraction(skills: dict[str, Any]) -> CVExtraction:
    return CVExtraction.model_validate({"is_cv": True, "cv": {"skills": skills}})


def test_a_skill_the_model_wrote_only_under_a_heading_is_added_to_the_list() -> None:
    result = _extraction(
        {
            "technical_skills": ["Python"],
            "categories": [{"name": "Data", "skills": ["Python", "Pandas"]}],
        }
    )

    assert result.cv is not None
    assert result.cv.skills.technical_skills == ["Python", "Pandas"]
    assert result.cv.skills.categories[0].skills == ["Python", "Pandas"]


def test_a_skill_is_added_to_the_list_once_whatever_its_case() -> None:
    result = _extraction(
        {
            "technical_skills": ["python"],
            "categories": [
                {"name": "A", "skills": ["Python", " PYTHON "]},
                {"name": "B", "skills": ["Pandas", "pandas"]},
            ],
        }
    )

    assert result.cv is not None
    assert result.cv.skills.technical_skills == ["python", "Pandas"]


def test_headings_with_no_plain_list_still_fill_the_list() -> None:
    result = _extraction({"categories": [{"name": "Data", "skills": ["Pandas"]}]})

    assert result.cv is not None
    assert result.cv.skills.technical_skills == ["Pandas"]


@pytest.mark.parametrize(
    "answer",
    [
        {"is_cv": True, "cv": {"skills": {"categories": "Data: Pandas"}}},
        {"is_cv": True, "cv": {"skills": {"technical_skills": "Python", "categories": []}}},
        {"is_cv": True, "cv": {"skills": {"categories": [{"name": "Data", "skills": "Pandas"}]}}},
    ],
)
def test_an_answer_of_the_wrong_shape_is_still_refused(answer: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        CVExtraction.model_validate(answer)


def test_a_non_cv_answer_has_no_cv_to_merge_into() -> None:
    result = CVExtraction.model_validate({"is_cv": False, "cv": None})

    assert result.cv is None


# --- the summary ---------------------------------------------------------------------------


def test_a_summary_written_as_bullets_keeps_one_line_per_bullet() -> None:
    cv = CV.model_validate({"summary": "First point.\nSecond point.\nThird point."})

    assert cv.summary is not None
    assert cv.summary.splitlines() == ["First point.", "Second point.", "Third point."]


# --- the prompt ----------------------------------------------------------------------------


def test_the_prompt_version_was_raised() -> None:
    assert PROMPT_VERSION == "cv_extraction_v2"


@pytest.mark.parametrize(
    "phrase",
    [
        "leadership_and_volunteering",
        "references",
        "skills.categories",
        "subtitle",
        "one line per bullet",
        "Never build an e-mail address",
    ],
)
def test_the_prompt_asks_for_the_new_sections(phrase: str) -> None:
    assert phrase in CV_EXTRACTION_SYSTEM_PROMPT


def test_the_prompt_no_longer_tells_the_model_to_ignore_references() -> None:
    assert "hobbies, references" not in CV_EXTRACTION_SYSTEM_PROMPT
    assert "(hobbies, declarations)" in CV_EXTRACTION_SYSTEM_PROMPT


def test_the_prompt_still_forbids_inventing_things() -> None:
    assert "Never infer, assume, guess or add" in CV_EXTRACTION_SYSTEM_PROMPT
    assert "References available on request" in CV_EXTRACTION_SYSTEM_PROMPT


def test_a_group_does_not_keep_a_skill_that_is_only_a_soft_skill() -> None:
    skills = SkillSet.model_validate(
        {
            "technical_skills": ["Python"],
            "soft_skills": ["Teamwork"],
            "categories": [{"name": "Mixed", "skills": ["Python", "Teamwork"]}],
        }
    )

    assert skills.categories[0].skills == ["Python"]


def test_a_reference_name_of_only_spaces_is_not_a_name() -> None:
    with pytest.raises(ValidationError):
        CV.model_validate({"references": [{"name": "  ", "email": "a@b.co"}]})
