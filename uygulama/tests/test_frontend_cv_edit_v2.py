"""S7-3: the Review form edits the sections of schema v2 (form to CV and back, no Streamlit).

References, leadership and volunteering, project role/supervisor/dates, a position's subtitle,
skill groups and a summary with bullets. All data is fictional.
"""

import copy
import random
from typing import Any

import pytest

from app.schemas.cv import CV
from frontend import cv_edit
from frontend.cv_edit import (
    MAX_LINES,
    MAX_SKILLS,
    MAX_TEXT_CHARS,
    REMOVE,
    SKILL_GROUPS_DRAFT,
    build_cv,
    changed_sections,
    draft_from_cv,
)

REFERENCES = [
    {
        "name": "Dr. Jane Doe",
        "title": "Supervisor",
        "organization": "Example University",
        "email": "jane.doe@example.com",
        "phone": None,
    },
    {"name": "Prof. John Roe", "title": None, "organization": None, "email": None, "phone": None},
]
LEADERSHIP = [
    {
        "organization": "Robotics Club",
        "role": "Member",
        "start_date": "2026-07",
        "end_date": "Present",
        "bullet_points": ["Weekly workshops."],
    }
]


def full_cv() -> dict[str, Any]:
    return CV.model_validate(
        {
            "contact": {"full_name": "Ayşe Yılmaz"},
            "summary": "First point.\nSecond point.",
            "work_experience": [
                {
                    "company": "Example University",
                    "job_title": "Research Trainee",
                    "subtitle": "AI in Healthcare | Supervisor: Dr. X",
                    "bullet_points": ["Built a pipeline."],
                },
                {"company": "Other Co", "job_title": "Intern"},
            ],
            "skills": {
                "technical_skills": ["Python", "SQL", "Pandas", "Git"],
                "soft_skills": ["Teamwork"],
                "categories": [
                    {"name": "Languages", "skills": ["Python", "SQL"]},
                    {"name": "Tools", "skills": ["Git"]},
                ],
            },
            "projects": [
                {
                    "name": "L-Timer",
                    "role": "Data Engineer",
                    "organization_or_supervisor": "Supervisor: Prof. X",
                    "start_date": "2026-02",
                    "end_date": "2026-09",
                },
                {"name": "Bookstore analysis", "start_date": "2026-03"},
            ],
            "leadership_and_volunteering": LEADERSHIP,
            "references": REFERENCES,
        }
    ).model_dump()


OLD_SHAPE: dict[str, Any] = {
    "contact": {"full_name": "Ayşe Yılmaz"},
    "projects": [{"name": "L-Timer"}],
    "work_experience": [{"company": "Co"}],
    "skills": {"technical_skills": ["Python"], "soft_skills": []},
}


def untouched(cv: dict[str, Any]) -> dict[str, Any]:
    """What the page hands over when the person changed nothing (skills as table rows)."""
    draft = draft_from_cv(cv)
    draft["skills"] = {key: cv_edit.skill_rows(items) for key, items in draft["skills"].items()}
    return draft


def built(draft: dict[str, Any]) -> dict[str, Any]:
    result = build_cv(draft)
    assert result.cv is not None, result.errors
    return result.cv


def problems(draft: dict[str, Any]) -> list[str]:
    result = build_cv(draft)
    assert result.cv is None
    return result.errors


# --- nothing changed: nothing lost, nothing added -------------------------------------------


def test_pressing_save_without_a_change_gives_the_same_cv() -> None:
    cv = full_cv()

    assert built(untouched(cv)) == cv
    assert changed_sections(cv, built(untouched(cv))) == []


def test_a_cv_in_the_old_shape_does_not_get_new_keys() -> None:
    cv = built(untouched(OLD_SHAPE))

    assert "references" not in cv and "leadership_and_volunteering" not in cv
    assert "categories" not in cv["skills"]
    assert "role" not in cv["projects"][0] and "subtitle" not in cv["work_experience"][0]
    assert "start_date" not in cv["projects"][0]


def test_what_the_form_builds_for_a_full_cv_is_accepted_by_the_real_schema() -> None:
    cv = built(untouched(full_cv()))

    assert CV.model_validate(cv).model_dump() == full_cv()


def test_building_never_changes_or_shares_the_draft() -> None:
    draft = untouched(full_cv())
    snapshot = copy.deepcopy(draft)

    cv = built(draft)
    cv["references"].append({"name": "Mutated"})
    cv["skills"]["categories"][0]["skills"].append("Mutated")

    assert draft == snapshot


# --- the new fields of existing entries -----------------------------------------------------


def test_a_subtitle_and_the_project_fields_can_be_edited() -> None:
    draft = untouched(full_cv())
    draft["work_experience"][0]["subtitle"] = "  New   topic "
    project = draft["projects"][0]
    project.update(role="Lead", organization_or_supervisor="Prof. Y", start_date="2026-01")
    project["end_date"] = ""

    cv = built(draft)

    assert cv["work_experience"][0]["subtitle"] == "New topic"
    assert cv["projects"][0]["role"] == "Lead"
    assert cv["projects"][0]["organization_or_supervisor"] == "Prof. Y"
    assert (cv["projects"][0]["start_date"], cv["projects"][0]["end_date"]) == ("2026-01", None)
    assert CV.model_validate(cv)


def test_a_cleared_optional_field_becomes_none_when_the_cv_had_the_key() -> None:
    draft = untouched(full_cv())
    draft["projects"][0]["role"] = "  "

    assert built(draft)["projects"][0]["role"] is None


def test_an_optional_key_the_cv_never_had_appears_once_it_is_filled_in() -> None:
    draft = untouched(OLD_SHAPE)
    draft["projects"][0]["role"] = "Lead"
    draft["work_experience"][0]["subtitle"] = "Team"

    cv = built(draft)

    assert cv["projects"][0]["role"] == "Lead" and cv["work_experience"][0]["subtitle"] == "Team"
    assert "organization_or_supervisor" not in cv["projects"][0]


def test_a_new_project_only_has_the_keys_it_was_given() -> None:
    draft = untouched(OLD_SHAPE)
    draft["projects"].append({"name": "New", "start_date": "2025-05"})

    new = built(draft)["projects"][1]

    assert new["start_date"] == "2025-05" and "role" not in new and "end_date" not in new


@pytest.mark.parametrize(
    ("section", "field"),
    [
        ("projects", "start_date"),
        ("projects", "end_date"),
        ("leadership_and_volunteering", "end_date"),
    ],
)
def test_the_new_date_fields_get_the_same_date_warning(section: str, field: str) -> None:
    draft = untouched(full_cv())
    draft[section][0][field] = "next spring"

    result = build_cv(draft)

    assert result.cv is not None
    assert any("next spring" in warning and "YYYY-MM" in warning for warning in result.warnings)


def test_a_leadership_role_that_ends_before_it_starts_is_a_warning() -> None:
    draft = untouched(full_cv())
    draft["leadership_and_volunteering"][0].update(start_date="2026-09", end_date="2026-01")

    result = build_cv(draft)

    assert any("starts after it ends" in warning for warning in result.warnings)


# --- references ----------------------------------------------------------------------------


def test_a_reference_can_be_edited_added_and_removed() -> None:
    draft = untouched(full_cv())
    draft["references"][0]["title"] = " Head of lab "
    draft["references"][1][REMOVE] = True
    draft["references"].append({"name": "Cem Test", "email": "cem@example.com"})

    refs = built(draft)["references"]

    assert [r["name"] for r in refs] == ["Dr. Jane Doe", "Cem Test"]
    assert refs[0]["title"] == "Head of lab"
    assert refs[1] == {
        "name": "Cem Test", "title": None, "organization": None, "email": "cem@example.com",
        "phone": None,
    }  # fmt: skip


def test_a_reference_must_have_a_name() -> None:
    draft = untouched(full_cv())
    draft["references"].append({"name": " ", "title": "Boss"})

    assert problems(draft) == ["Reference 3: fill in the name, or remove the entry."]


def test_a_blank_new_reference_row_is_ignored() -> None:
    draft = untouched(full_cv())
    draft["references"].append(
        {"name": "", "title": "", "organization": "", "email": "", "phone": ""}
    )

    assert len(built(draft)["references"]) == 2


def test_all_references_removed_leaves_an_empty_list_when_the_cv_had_the_key() -> None:
    draft = untouched(full_cv())
    for entry in draft["references"]:
        entry[REMOVE] = True

    assert built(draft)["references"] == []


def test_no_references_and_none_typed_leaves_the_key_out() -> None:
    assert "references" not in built(untouched(OLD_SHAPE))


def test_typing_the_first_reference_creates_the_section() -> None:
    draft = untouched(OLD_SHAPE)
    draft["references"].append({"name": "Cem Test"})

    assert built(draft)["references"][0]["name"] == "Cem Test"


def test_a_reference_field_longer_than_the_limit_is_refused_with_its_place() -> None:
    draft = untouched(full_cv())
    draft["references"][0]["email"] = "x" * (MAX_TEXT_CHARS + 1)

    assert problems(draft) == [f"Reference 1, e-mail: longer than {MAX_TEXT_CHARS:,} characters."]


def test_more_references_than_the_limit_are_refused() -> None:
    draft = untouched(full_cv())
    draft["references"] = [{"name": f"Person {n}"} for n in range(cv_edit.MAX_ENTRIES + 1)]

    assert problems(draft) == [f"References: at most {cv_edit.MAX_ENTRIES} entries."]


# --- leadership and volunteering -------------------------------------------------------------


def test_a_leadership_role_can_be_edited_added_and_removed() -> None:
    draft = untouched(full_cv())
    draft["leadership_and_volunteering"][0]["role"] = "President"
    draft["leadership_and_volunteering"][0]["bullet_points"] = "• Ran workshops\n\n- Led 4 people"
    draft["leadership_and_volunteering"].append({"role": "Volunteer"})

    roles = built(draft)["leadership_and_volunteering"]

    assert roles[0]["role"] == "President"
    assert roles[0]["bullet_points"] == ["Ran workshops", "Led 4 people"]
    assert roles[1]["role"] == "Volunteer" and roles[1]["organization"] is None


def test_a_leadership_role_needs_an_organization_or_a_role() -> None:
    draft = untouched(full_cv())
    draft["leadership_and_volunteering"].append({"bullet_points": ["Something"]})

    assert problems(draft) == [
        "Leadership or volunteering role 2: fill in the organization or role, or remove the entry."
    ]


def test_leadership_bullets_have_the_same_limits_as_other_bullets() -> None:
    draft = untouched(full_cv())
    draft["leadership_and_volunteering"][0]["bullet_points"] = ["x"] * (MAX_LINES + 1)

    assert problems(draft) == [
        f"Leadership or volunteering role 1, what you did: at most {MAX_LINES} lines."
    ]


def test_removing_the_only_role_leaves_an_empty_list_when_the_cv_had_the_key() -> None:
    draft = untouched(full_cv())
    draft["leadership_and_volunteering"][0][REMOVE] = True

    assert built(draft)["leadership_and_volunteering"] == []


# --- the summary: one point per line ---------------------------------------------------------


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("One.\nTwo.", "One.\nTwo."),
        ("  • One.  \n\n  - Two.\n* Three.", "One.\nTwo.\nThree."),
        ("A single paragraph with   spaces.", "A single paragraph with spaces."),
        ("  \n  ", None),
        ("", None),
    ],
)
def test_the_summary_keeps_one_point_per_line(typed: str, expected: str | None) -> None:
    draft = untouched(full_cv())
    draft["summary"] = typed

    assert built(draft)["summary"] == expected


def test_a_summary_with_too_many_points_or_a_point_that_is_too_long_is_refused() -> None:
    draft = untouched(full_cv())

    draft["summary"] = "\n".join(["point"] * (MAX_LINES + 1))
    assert problems(draft) == [f"Summary: at most {MAX_LINES} lines."]
    draft["summary"] = "short\n" + "x" * (cv_edit.MAX_LINE_CHARS + 1)
    assert problems(draft) == [
        f"Summary: a line is longer than {cv_edit.MAX_LINE_CHARS:,} characters."
    ]


def test_a_single_long_paragraph_is_only_limited_in_its_total_length() -> None:
    draft = untouched(full_cv())

    draft["summary"] = "x" * (cv_edit.MAX_LINE_CHARS + 500)
    assert built(draft)["summary"] == "x" * (cv_edit.MAX_LINE_CHARS + 500)
    draft["summary"] = "x" * (MAX_TEXT_CHARS + 1)
    assert problems(draft) == [f"Summary: longer than {MAX_TEXT_CHARS:,} characters."]


# --- skill groups --------------------------------------------------------------------------


def group(draft: dict[str, Any], index: int) -> dict[str, Any]:
    entry: dict[str, Any] = draft[SKILL_GROUPS_DRAFT][index]
    return entry


def test_a_group_can_be_renamed_and_its_skills_changed() -> None:
    draft = untouched(full_cv())
    group(draft, 0).update(name=" Programming  languages ", skills="Python\n• Pandas")

    groups = built(draft)["skills"]["categories"]

    assert groups == [
        {"name": "Programming languages", "skills": ["Python", "Pandas"]},
        {"name": "Tools", "skills": ["Git"]},
    ]


def test_a_skill_typed_in_a_group_that_was_never_listed_is_added_to_the_list() -> None:
    draft = untouched(full_cv())
    group(draft, 1)["skills"] = "Git\nDocker"

    result = build_cv(draft)

    assert result.cv is not None
    assert result.cv["skills"]["technical_skills"] == ["Python", "SQL", "Pandas", "Git", "Docker"]
    assert result.cv["skills"]["categories"][1]["skills"] == ["Git", "Docker"]
    assert result.warnings == [
        "Skill group 2 (Tools): Docker added to your technical skills, "
        "because they were not listed there."
    ]
    assert CV.model_validate(result.cv)


def test_a_skill_removed_from_the_list_leaves_its_group() -> None:
    draft = untouched(full_cv())
    draft["skills"]["technical_skills"] = [
        row for row in draft["skills"]["technical_skills"] if row[cv_edit.SKILL_COLUMN] != "SQL"
    ]

    cv = built(draft)

    assert cv["skills"]["technical_skills"] == ["Python", "Pandas", "Git"]
    assert cv["skills"]["categories"][0] == {"name": "Languages", "skills": ["Python"]}


def test_a_group_whose_skills_were_all_removed_is_left_out_with_a_note() -> None:
    draft = untouched(full_cv())
    draft["skills"]["technical_skills"] = [
        row for row in draft["skills"]["technical_skills"] if row[cv_edit.SKILL_COLUMN] != "Git"
    ]

    result = build_cv(draft)

    assert result.cv is not None
    assert [g["name"] for g in result.cv["skills"]["categories"]] == ["Languages"]
    assert result.warnings == ["Skill group 2 (Tools): no skills left in it, so it was left out."]


def test_a_group_can_be_added_and_removed() -> None:
    draft = untouched(full_cv())
    draft[SKILL_GROUPS_DRAFT][1][REMOVE] = True
    draft[SKILL_GROUPS_DRAFT].append({"name": "Data", "skills": "Pandas\npandas"})

    groups = built(draft)["skills"]["categories"]

    assert groups == [
        {"name": "Languages", "skills": ["Python", "SQL"]},
        {"name": "Data", "skills": ["Pandas"]},  # written twice in one group: kept once
    ]


def test_a_group_with_skills_needs_a_name() -> None:
    draft = untouched(full_cv())
    draft[SKILL_GROUPS_DRAFT].append({"name": " ", "skills": "Python"})

    assert problems(draft) == ["Skill group 3: fill in the name, or remove the group."]


def test_a_blank_group_row_is_ignored() -> None:
    draft = untouched(full_cv())
    draft[SKILL_GROUPS_DRAFT].append({"name": "", "skills": ""})

    assert len(built(draft)["skills"]["categories"]) == 2


def test_removing_every_group_keeps_an_empty_list_when_the_cv_had_the_key() -> None:
    draft = untouched(full_cv())
    for entry in draft[SKILL_GROUPS_DRAFT]:
        entry[REMOVE] = True

    assert built(draft)["skills"]["categories"] == []


def test_without_groups_and_none_typed_the_key_stays_out() -> None:
    assert "categories" not in built(untouched(OLD_SHAPE))["skills"]


def test_typing_the_first_group_creates_the_key_and_lists_its_new_skills() -> None:
    draft = untouched(OLD_SHAPE)
    draft[SKILL_GROUPS_DRAFT] = [{"name": "Languages", "skills": "Python\nGo"}]

    cv = built(draft)

    assert cv["skills"]["categories"] == [{"name": "Languages", "skills": ["Python", "Go"]}]
    assert cv["skills"]["technical_skills"] == ["Python", "Go"]


def test_a_group_name_or_group_that_is_too_long_is_refused() -> None:
    draft = untouched(full_cv())
    group(draft, 0)["name"] = "n" * (MAX_TEXT_CHARS + 1)
    assert problems(draft) == [
        f"Skill group 1: the name is longer than {MAX_TEXT_CHARS:,} characters."
    ]

    draft = untouched(full_cv())
    group(draft, 0)["skills"] = [f"skill{n}" for n in range(MAX_SKILLS + 1)]
    assert any(error.startswith("Skill group 1: at most") for error in problems(draft))


def test_skills_added_by_groups_cannot_push_the_list_over_the_limit() -> None:
    draft = untouched(full_cv())
    draft["skills"]["technical_skills"] = [
        {cv_edit.SKILL_COLUMN: f"s{n}"} for n in range(MAX_SKILLS)
    ]
    draft[cv_edit.EXTRA]["listed"] = []
    draft[SKILL_GROUPS_DRAFT] = [{"name": "More", "skills": "one more"}]

    assert problems(draft) == [f"Technical skills: at most {MAX_SKILLS} skills."]


# --- a draft that was tampered with or is half empty ----------------------------------------


@pytest.mark.parametrize(
    "extra",
    [None, "text", 7, ["x"], {"sections": "references", "groups": "yes", "listed": [1, None]}],
)
def test_a_damaged_memory_of_the_draft_does_not_break_the_build(extra: Any) -> None:
    draft = untouched(full_cv())
    draft[cv_edit.EXTRA] = extra

    cv = built(draft)

    assert CV.model_validate(cv)
    assert cv["references"] == REFERENCES  # filled-in sections are kept whatever the memory says


@pytest.mark.parametrize("extra", [None, "x", {"a": 1}, [1, None, "role"], [["x"], {"a": 1}]])
def test_a_damaged_memory_of_an_entry_does_not_break_the_build(extra: Any) -> None:
    draft = untouched(full_cv())
    draft["projects"][0][cv_edit.EXTRA] = extra
    draft["projects"][1][cv_edit.EXTRA] = extra

    cv = built(draft)

    assert CV.model_validate(cv)
    assert cv["projects"][0]["role"] == "Data Engineer"  # a filled-in field is never dropped


def test_a_non_list_group_section_or_group_entries_that_are_not_mappings_count_as_empty() -> None:
    draft = untouched(full_cv())
    draft[SKILL_GROUPS_DRAFT] = "nope"
    assert built(draft)["skills"]["categories"] == []  # the CV had the key: stays, empty

    draft[SKILL_GROUPS_DRAFT] = [None, 3, "x", ["y"], {"name": "Ok", "skills": ["Python"]}]
    assert built(draft)["skills"]["categories"] == [{"name": "Ok", "skills": ["Python"]}]


def test_unknown_keys_in_the_draft_are_not_built() -> None:
    draft = untouched(full_cv())
    draft["secret"] = [{"name": "x"}]
    draft["references"][0]["age"] = 41

    cv = built(draft)

    assert "secret" not in cv and "age" not in cv["references"][0]


def test_wrong_types_in_the_draft_count_as_empty_for_the_new_fields() -> None:
    draft = untouched(full_cv())
    draft["references"][0]["email"] = ["not", "text"]
    draft["leadership_and_volunteering"][0]["role"] = 5
    draft["projects"][0]["role"] = {"x": 1}
    draft["work_experience"][0]["subtitle"] = 3.5
    draft["leadership_and_volunteering"] = "not a list"
    draft["references"].append("not a mapping")

    cv = built(draft)

    assert cv["references"][0]["email"] is None
    assert cv["projects"][0]["role"] is None and cv["work_experience"][0]["subtitle"] is None
    assert cv["leadership_and_volunteering"] == []  # the CV had the key


def test_the_draft_of_wrong_typed_source_data_is_clean() -> None:
    cv = full_cv()
    cv["projects"][0]["role"] = ["Data", "Engineer"]
    cv["projects"][0]["start_date"] = 2026
    cv["references"] = "nope"
    cv["leadership_and_volunteering"] = [None, 5, {"role": ["x"]}]
    cv["skills"]["categories"] = [
        None,
        {"name": 3, "skills": "x"},
        {"name": "G", "skills": [1, "Git"]},
    ]

    draft = draft_from_cv(cv)

    assert draft["projects"][0]["role"] == "" and draft["projects"][0]["start_date"] == ""
    assert draft["references"] == []
    assert [entry["role"] for entry in draft["leadership_and_volunteering"]] == ["", "", ""]
    assert draft[SKILL_GROUPS_DRAFT] == [
        {"name": "", "skills": []},
        {"name": "", "skills": []},
        {"name": "G", "skills": ["Git"]},
    ]
    # the presence memory only counts what a CV really had
    assert draft[cv_edit.EXTRA]["sections"] == ["leadership_and_volunteering", "references"]
    assert draft[cv_edit.EXTRA]["groups"] is True


def test_a_draft_remembers_the_optional_keys_of_each_entry() -> None:
    draft = draft_from_cv(full_cv())

    assert draft["projects"][0][cv_edit.EXTRA] == [
        "role", "organization_or_supervisor", "start_date", "end_date"
    ]  # fmt: skip
    assert draft["projects"][1][cv_edit.EXTRA][-2:] == ["start_date", "end_date"]
    assert draft_from_cv(OLD_SHAPE)["projects"][0][cv_edit.EXTRA] == []
    assert draft_from_cv(OLD_SHAPE)[cv_edit.EXTRA] == {
        "sections": [], "groups": False, "listed": ["Python"],
        "attested": [], "attested_key": False,
        "attested_languages": [], "attested_languages_key": False,
    }  # fmt: skip


# --- what changed ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("section", "title"),
    [
        ("references", "References"),
        ("leadership_and_volunteering", "Leadership and volunteering"),
        ("projects", "Projects"),
    ],
)
def test_changed_sections_names_the_new_sections(section: str, title: str) -> None:
    draft = untouched(full_cv())
    draft[section][0]["name" if section != "leadership_and_volunteering" else "role"] = "Changed"

    assert changed_sections(full_cv(), built(draft)) == [title]


def test_a_changed_skill_group_counts_as_a_change_of_the_skills() -> None:
    draft = untouched(full_cv())
    group(draft, 0)["name"] = "Changed"

    assert changed_sections(full_cv(), built(draft)) == ["Skills"]


# --- the form never produces a CV the real schema refuses ------------------------------------


@pytest.mark.parametrize("seed", range(60))
def test_whatever_the_form_builds_the_real_schema_accepts_and_does_not_change(seed: int) -> None:
    rng = random.Random(seed)
    draft = untouched(full_cv())
    words = ["alpha", "  beta  ", "", "• gamma", "2026-05", "Present", "x\ny", "é ü ş"]
    for section in ("references", "leadership_and_volunteering", "projects", "work_experience"):
        for entry in draft[section]:
            for key, value in entry.items():
                if key in {cv_edit.EXTRA, REMOVE}:
                    continue
                if isinstance(value, list):
                    entry[key] = [rng.choice(words) for _ in range(rng.randint(0, 3))]
                elif rng.random() < 0.5:
                    entry[key] = rng.choice(words)
            entry[REMOVE] = rng.random() < 0.2
    draft["summary"] = "\n".join(rng.choice(words) for _ in range(rng.randint(0, 4)))
    for entry in draft[SKILL_GROUPS_DRAFT]:
        entry["name"] = rng.choice(["Group", "", " G2 "])
        entry["skills"] = "\n".join(
            rng.choice(["Python", "Git", "New", "", "SQL"]) for _ in range(3)
        )

    result = build_cv(draft)

    if result.cv is None:
        assert result.errors  # a refusal always says why
        return
    validated = CV.model_validate(result.cv)
    assert validated.model_dump(mode="json") == result.cv
    for entry in result.cv["skills"].get("categories", []):  # a group shows listed skills only
        assert set(entry["skills"]) <= set(result.cv["skills"]["technical_skills"])


def test_a_new_skill_typed_in_two_groups_is_added_to_the_list_once() -> None:
    draft = untouched(full_cv())
    group(draft, 0)["skills"] = "Python\nRust"
    group(draft, 1)["skills"] = "Git\nrust"

    cv = built(draft)

    listed = [skill.casefold() for skill in cv["skills"]["technical_skills"]]
    assert listed.count("rust") == 1
    assert [g["skills"] for g in cv["skills"]["categories"]] == [
        ["Python", "Rust"],
        ["Git", "rust"],
    ]


def test_a_list_that_is_too_long_before_and_after_the_groups_is_reported_once() -> None:
    draft = untouched(full_cv())
    draft["skills"]["technical_skills"] = [
        {cv_edit.SKILL_COLUMN: f"s{n}"} for n in range(MAX_SKILLS + 1)
    ]

    assert problems(draft) == [f"Technical skills: at most {MAX_SKILLS} skills."]


def test_a_skill_of_a_group_that_is_too_long_for_the_list_is_reported() -> None:
    draft = untouched(full_cv())
    group(draft, 0)["skills"] = "x" * (cv_edit.MAX_SKILL_CHARS + 1)

    assert problems(draft) == [
        f"Technical skills: a skill is longer than {cv_edit.MAX_SKILL_CHARS} characters."
    ]


def test_a_summary_of_exactly_the_limits_is_accepted() -> None:
    draft = untouched(full_cv())

    draft["summary"] = "\n".join(["point"] * MAX_LINES)
    assert built(draft)["summary"].count("\n") == MAX_LINES - 1
    draft["summary"] = "short\n" + "x" * cv_edit.MAX_LINE_CHARS
    assert built(draft)["summary"].endswith("x" * cv_edit.MAX_LINE_CHARS)
