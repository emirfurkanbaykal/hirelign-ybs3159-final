"""The form behind "Review and edit" (S6-3): a CV that was typed can never be a CV the backend
refuses. The real schema of the API is used here, in the tests only, to prove the two agree."""

import copy
import random
import string
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.cv import CV
from frontend import cv_edit
from frontend.cv_edit import REMOVE, SKILL_COLUMN, build_cv, draft_from_cv
from tests.optimization_samples import sample_cv

SCHEMA_KEYS = {
    "contact": {
        "full_name",
        "email",
        "phone",
        "location",
        "linkedin_url",
        "github_url",
        "website_url",
    },
    "education": {
        "institution",
        "degree",
        "field_of_study",
        "location",
        "start_date",
        "end_date",
        "gpa",
        "highlights",
    },
    "work_experience": {
        "company",
        "job_title",
        "subtitle",
        "location",
        "start_date",
        "end_date",
        "bullet_points",
    },
    "projects": {
        "name",
        "role",
        "organization_or_supervisor",
        "start_date",
        "end_date",
        "description",
        "technologies",
        "url",
        "bullet_points",
    },
    "certifications": {"name", "issuer", "date"},
    "languages": {"name", "proficiency"},
    "leadership_and_volunteering": {
        "organization",
        "role",
        "start_date",
        "end_date",
        "bullet_points",
    },
    "references": {"name", "title", "organization", "email", "phone"},
}


def rich_cv() -> dict[str, Any]:
    return CV.model_validate(
        {
            "contact": {"full_name": "Ayşe Yılmaz", "email": "a@b.co", "location": "Bursa"},
            "summary": "Data scientist.\nLikes clean data.",
            "education": [
                {
                    "institution": "Uni",
                    "degree": "BSc",
                    "start_date": "2019-09",
                    "end_date": "2023-06",
                    "gpa": "3.4/4",
                    "highlights": ["Honors", "Thesis"],
                }
            ],
            "work_experience": [
                {
                    "company": "Acme",
                    "job_title": "Intern",
                    "start_date": "2023-07",
                    "end_date": "Present",
                    "bullet_points": ["Built a model", "Wrote tests"],
                }
            ],
            "skills": {"technical_skills": ["Python", "SQL"], "soft_skills": ["Teamwork"]},
            "projects": [{"name": "Shop", "technologies": ["Docker"], "bullet_points": ["Did it"]}],
            "certifications": [{"name": "Cert", "issuer": "Org", "date": "2022-01"}],
            "languages": [{"name": "English", "proficiency": "B2"}],
        }
    ).model_dump(mode="json")


def edits_of(cv: dict[str, Any]) -> dict[str, Any]:
    """What the page hands over when the person changed nothing."""
    draft = draft_from_cv(cv)
    draft["skills"] = {key: cv_edit.skill_rows(items) for key, items in draft["skills"].items()}
    return draft


# === the CV into a draft ==============================================================


def test_a_draft_has_every_field_of_the_schema() -> None:
    draft = draft_from_cv(rich_cv())

    assert set(draft["contact"]) == SCHEMA_KEYS["contact"]
    for section in SCHEMA_KEYS:
        if section == "contact":
            continue
        entries = draft[section] or draft_from_cv({section: [{}]})[section]
        assert set(entries[0]) - {cv_edit.EXTRA} == SCHEMA_KEYS[section]
    assert set(draft["skills"]) == {"technical_skills", "soft_skills"}


def test_an_empty_cv_gives_a_complete_empty_draft() -> None:
    draft = draft_from_cv({})

    assert draft["summary"] == "" and draft["education"] == []
    assert draft["contact"] == {key: "" for key in SCHEMA_KEYS["contact"]}
    assert draft["skills"] == {"technical_skills": [], "soft_skills": []}


@pytest.mark.parametrize(
    "cv",
    [
        {"contact": "not a mapping", "skills": ["python"], "education": "no", "summary": 5},
        {"contact": None, "skills": None, "education": [None, 3, "x", []]},
        {"work_experience": [{"company": 7, "bullet_points": "one line", "start_date": ["x"]}]},
        {"personal": {"full_name": "Ada Test"}, "skills": ["python"]},  # the shape of the test CV
    ],
)
def test_a_cv_of_an_unexpected_shape_still_gives_a_well_typed_draft(cv: dict[str, Any]) -> None:
    draft = draft_from_cv(cv)

    assert all(isinstance(value, str) for value in draft["contact"].values())
    assert isinstance(draft["summary"], str)
    assert all(isinstance(items, list) for items in draft["skills"].values())
    for entry in draft["work_experience"]:
        assert isinstance(entry["company"], str) and isinstance(entry["bullet_points"], list)


def test_none_becomes_an_empty_text_not_the_word_none() -> None:
    draft = draft_from_cv({"contact": {"email": None}, "summary": None})

    assert draft["contact"]["email"] == "" and draft["summary"] == ""


def test_at_most_the_allowed_number_of_entries_is_read() -> None:
    many = {"languages": [{"name": f"L{i}"} for i in range(cv_edit.MAX_ENTRIES + 20)]}

    assert len(draft_from_cv(many)["languages"]) == cv_edit.MAX_ENTRIES


# === nothing changed: the same CV comes back =========================================


def test_a_form_nobody_touched_gives_back_the_same_cv() -> None:
    cv = rich_cv()

    result = build_cv(edits_of(cv))

    assert result.errors == [] and result.cv == cv


def test_the_cv_of_an_unedited_form_is_accepted_by_the_real_schema() -> None:
    result = build_cv(edits_of(sample_cv().model_dump(mode="json")))

    assert result.cv is not None
    assert CV.model_validate(result.cv).model_dump(mode="json") == result.cv


def test_the_built_cv_has_every_key_even_from_an_empty_form() -> None:
    result = build_cv({})

    assert result.cv is not None
    assert set(result.cv) == {
        "contact", "summary", "education", "work_experience", "skills",
        "projects", "certifications", "languages",
    }  # fmt: skip
    assert set(result.cv["contact"]) == SCHEMA_KEYS["contact"]
    assert result.cv["skills"] == {"technical_skills": [], "soft_skills": []}
    CV.model_validate(result.cv)


def test_the_keys_are_in_the_order_of_the_schema() -> None:
    result = build_cv({})
    assert result.cv is not None
    optional = {spec.key for spec in cv_edit.SECTIONS if spec.optional}  # only there when needed
    assert list(result.cv) == [key for key in CV.model_fields if key not in optional]


def test_the_keys_of_a_cv_with_every_section_are_in_the_order_of_the_schema() -> None:
    result = build_cv(draft_from_cv(CV.model_validate({"references": []}).model_dump()))
    assert result.cv is not None
    assert list(result.cv) == list(CV.model_fields)


# === what the person can change ======================================================


def test_a_corrected_text_a_new_skill_and_a_new_date_are_saved() -> None:
    edits = edits_of(rich_cv())
    edits["contact"]["full_name"] = "Ayşe Y."
    edits["skills"]["technical_skills"].append({SKILL_COLUMN: "Docker"})
    edits["work_experience"][0]["end_date"] = "2024-01"

    cv = build_cv(edits).cv

    assert cv is not None
    assert cv["contact"]["full_name"] == "Ayşe Y."
    assert cv["skills"]["technical_skills"] == ["Python", "SQL", "Docker"]
    assert cv["work_experience"][0]["end_date"] == "2024-01"
    CV.model_validate(cv)


def test_bullet_points_are_one_per_line_and_pasted_bullets_are_cleaned() -> None:
    edits = edits_of(rich_cv())
    edits["work_experience"][0][
        "bullet_points"
    ] = "• Built a model\n- Wrote tests\n\n   \n* Shipped it\n–  Fixed bugs"

    cv = build_cv(edits).cv

    assert cv is not None
    assert cv["work_experience"][0]["bullet_points"] == [
        "Built a model", "Wrote tests", "Shipped it", "Fixed bugs",
    ]  # fmt: skip


def test_a_dash_that_belongs_to_the_text_is_kept() -> None:
    edits = edits_of(rich_cv())
    edits["projects"][0]["bullet_points"] = "-5% error rate\nstate-of-the-art model\n-x"

    cv = build_cv(edits).cv

    assert cv is not None
    assert cv["projects"][0]["bullet_points"] == ["-5% error rate", "state-of-the-art model", "-x"]


def test_text_is_trimmed_and_one_line_and_a_summary_keeps_one_point_per_line() -> None:
    edits = edits_of(rich_cv())
    edits["contact"]["location"] = "  Bursa,\n  Türkiye  "
    edits["summary"] = "  First point.\n\n  • Second   point.  "

    cv = build_cv(edits).cv

    assert cv is not None
    assert cv["contact"]["location"] == "Bursa, Türkiye"
    assert cv["summary"] == "First point.\nSecond point."  # one point per line (S7-3)


def test_a_cleared_field_becomes_none_not_an_empty_text() -> None:
    edits = edits_of(rich_cv())
    edits["contact"]["email"] = "   "
    edits["summary"] = ""

    cv = build_cv(edits).cv

    assert cv is not None and cv["contact"]["email"] is None and cv["summary"] is None


def test_skills_are_trimmed_blank_rows_dropped_and_repeats_kept_once() -> None:
    edits = edits_of(rich_cv())
    edits["skills"]["technical_skills"] = [
        {SKILL_COLUMN: "  Python "}, {SKILL_COLUMN: ""}, {SKILL_COLUMN: None},
        {SKILL_COLUMN: "python"}, {SKILL_COLUMN: "SQL"}, {"other": "x"}, {SKILL_COLUMN: 5},
    ]  # fmt: skip

    cv = build_cv(edits).cv

    assert cv is not None and cv["skills"]["technical_skills"] == ["Python", "SQL"]


def test_skills_from_a_table_object_work_like_rows() -> None:
    class Table:
        def to_dict(self, orient: str) -> list[dict[str, Any]]:
            assert orient == "records"
            return [{SKILL_COLUMN: "Go"}, {SKILL_COLUMN: float("nan")}]

    assert cv_edit.skills_from_rows(Table()) == ["Go"]
    assert cv_edit.skills_from_rows(None) == []
    assert cv_edit.skills_from_rows("Python") == []
    assert cv_edit.skills_from_rows(["Python", " python", 3]) == ["Python"]


# === entries: add, remove, blank =====================================================


def test_a_new_entry_in_the_empty_slot_is_added() -> None:
    edits = edits_of(rich_cv())
    edits["education"].append(
        {**draft_from_cv({"education": [{}]})["education"][0], "institution": "New Uni"}
    )

    cv = build_cv(edits).cv

    assert cv is not None and [e["institution"] for e in cv["education"]] == ["Uni", "New Uni"]
    CV.model_validate(cv)


def test_an_empty_slot_is_ignored() -> None:
    edits = edits_of(rich_cv())
    edits["languages"].append(draft_from_cv({"languages": [{}]})["languages"][0])

    cv = build_cv(edits).cv

    assert cv is not None and len(cv["languages"]) == 1


def test_a_removed_entry_is_gone_and_the_others_keep_their_order() -> None:
    edits = edits_of(rich_cv())
    edits["languages"].append({"name": "German", "proficiency": "A2", REMOVE: False})
    edits["languages"][0][REMOVE] = True

    cv = build_cv(edits).cv

    assert cv is not None and [x["name"] for x in cv["languages"]] == ["German"]


def test_an_entry_whose_fields_were_all_cleared_counts_as_removed() -> None:
    edits = edits_of(rich_cv())
    for key in edits["certifications"][0]:
        edits["certifications"][0][key] = ""

    cv = build_cv(edits).cv

    assert cv is not None and cv["certifications"] == []


# === what the backend would refuse ===================================================


@pytest.mark.parametrize(
    ("section", "fields", "message"),
    [
        ("education", {"institution": "", "degree": "", "field_of_study": "", "gpa": "3.0"},
         "Education entry 1: fill in the institution or degree or field of study"),
        ("work_experience", {"company": "", "job_title": "", "bullet_points": "did things"},
         "Work experience entry 1: fill in the company or job title"),
        ("projects", {"name": "", "description": "a project"},
         "Project 1: fill in the name"),
        ("certifications", {"name": " ", "issuer": "Org"},
         "Certification 1: fill in the name"),
        ("languages", {"name": "", "proficiency": "B2"},
         "Language 1: fill in the language"),
    ],
)  # fmt: skip
def test_an_entry_that_names_nothing_is_refused_with_its_number(
    section: str, fields: dict[str, str], message: str
) -> None:
    edits = edits_of(rich_cv())
    edits[section][0].update(fields)

    result = build_cv(edits)

    assert result.cv is None
    assert any(message in error for error in result.errors), result.errors
    with pytest.raises(ValidationError):  # and the real schema agrees it would be refused
        CV.model_validate({**rich_cv(), section: [_as_schema(section, fields)]})


def _as_schema(section: str, fields: dict[str, str]) -> dict[str, Any]:
    return {key: (value or None) for key, value in fields.items() if key not in {"bullet_points"}}


def test_the_number_in_the_message_is_the_one_the_person_sees() -> None:
    edits = edits_of(rich_cv())
    edits["languages"].append({"name": "", "proficiency": "C1", REMOVE: False})  # the new slot: 2

    result = build_cv(edits)

    assert result.errors == ["Language 2: fill in the language, or remove the entry."]


def test_no_cv_is_returned_when_there_is_any_error() -> None:
    edits = edits_of(rich_cv())
    edits["languages"][0]["name"] = ""
    edits["contact"]["full_name"] = "x" * (cv_edit.MAX_TEXT_CHARS + 1)

    result = build_cv(edits)

    assert result.cv is None and len(result.errors) == 2


TOO_LONG = "x" * (cv_edit.MAX_TEXT_CHARS + 1)
TOO_LONG_LINE = "y" * (cv_edit.MAX_LINE_CHARS + 1)
TOO_MANY_LINES = "\n".join("z" for _ in range(cv_edit.MAX_LINES + 1))


@pytest.mark.parametrize(
    ("path", "value", "fragment"),
    [
        (("contact", "full_name"), TOO_LONG, "Contact, full name"),
        (("summary",), TOO_LONG, "Summary"),
        (("projects", 0, "description"), TOO_LONG, "Project 1, description"),
        (("work_experience", 0, "bullet_points"), TOO_LONG_LINE, "a line is longer"),
        (("work_experience", 0, "bullet_points"), TOO_MANY_LINES, "at most 50 lines"),
    ],
)
def test_limits_are_enforced(path: tuple[Any, ...], value: str, fragment: str) -> None:
    edits = edits_of(rich_cv())
    target: Any = edits
    for step in path[:-1]:
        target = target[step]
    target[path[-1]] = value

    result = build_cv(edits)

    assert result.cv is None and any(fragment in error for error in result.errors), result.errors


def test_the_limit_of_exactly_the_maximum_is_accepted() -> None:
    edits = edits_of(rich_cv())
    edits["summary"] = "x" * cv_edit.MAX_TEXT_CHARS
    edits["work_experience"][0]["bullet_points"] = "\n".join(
        "y" * cv_edit.MAX_LINE_CHARS for _ in range(cv_edit.MAX_LINES)
    )

    assert build_cv(edits).cv is not None


def test_too_many_or_too_long_skills_are_refused() -> None:
    edits = edits_of(rich_cv())
    edits["skills"]["technical_skills"] = [
        {SKILL_COLUMN: f"s{i}"} for i in range(cv_edit.MAX_SKILLS + 1)
    ]
    edits["skills"]["soft_skills"] = [{SKILL_COLUMN: "x" * (cv_edit.MAX_SKILL_CHARS + 1)}]

    result = build_cv(edits)

    assert result.cv is None
    assert any("Technical skills: at most 100 skills" in e for e in result.errors)
    assert any("Soft skills: a skill is longer than 100" in e for e in result.errors)


def test_exactly_the_maximum_number_of_skills_is_accepted() -> None:
    edits = edits_of(rich_cv())
    edits["skills"]["technical_skills"] = [
        {SKILL_COLUMN: f"s{i}"} for i in range(cv_edit.MAX_SKILLS)
    ]

    assert build_cv(edits).cv is not None


def test_too_many_entries_are_refused() -> None:
    edits = edits_of(rich_cv())
    edits["languages"] = [
        {"name": f"L{i}", "proficiency": ""} for i in range(cv_edit.MAX_ENTRIES + 1)
    ]

    result = build_cv(edits)

    assert result.cv is None and any("Languages: at most 50 entries" in e for e in result.errors)


# === dates ===========================================================================


@pytest.mark.parametrize(
    "date", ["2020", "2020-01", "2020-12", "Present", "present", "Devam ediyor", "Halen", "Günümüz"]
)
def test_a_date_the_backend_reads_raises_no_warning(date: str) -> None:
    edits = edits_of(rich_cv())
    edits["work_experience"][0]["start_date"] = "2000"
    edits["work_experience"][0]["end_date"] = date

    result = build_cv(edits)

    assert result.cv is not None and result.warnings == []


@pytest.mark.parametrize(
    "date", ["2019 - 2021", "Spring 2020", "2020-13", "2020-00", "01/2020", "20-01", "now"]
)
def test_another_date_is_kept_but_comes_with_a_warning(date: str) -> None:
    edits = edits_of(rich_cv())
    edits["work_experience"][0]["end_date"] = date

    result = build_cv(edits)

    assert result.cv is not None and result.cv["work_experience"][0]["end_date"] == date
    assert len(result.warnings) == 1
    assert (
        "Work experience entry 1, end date" in result.warnings[0]
        and "YYYY-MM" in result.warnings[0]
    )


def test_a_start_after_the_end_is_a_warning_not_an_error() -> None:
    edits = edits_of(rich_cv())
    edits["education"][0]["start_date"] = "2024-01"
    edits["education"][0]["end_date"] = "2023-06"

    result = build_cv(edits)

    assert result.cv is not None
    assert result.warnings == ["Education entry 1: it starts after it ends."]


@pytest.mark.parametrize(
    ("start", "end"), [("2023-06", "2023-06"), ("2023", "2023-01"), ("2022-12", "2023")]
)
def test_a_start_not_after_the_end_is_no_warning(start: str, end: str) -> None:
    edits = edits_of(rich_cv())
    edits["education"][0]["start_date"], edits["education"][0]["end_date"] = start, end

    assert build_cv(edits).warnings == []


def test_a_present_end_never_counts_as_before_the_start() -> None:
    edits = edits_of(rich_cv())
    edits["work_experience"][0]["start_date"] = "2023-07"
    edits["work_experience"][0]["end_date"] = "Present"

    assert build_cv(edits).warnings == []


def test_the_text_of_a_bad_date_is_in_the_warning_so_it_can_be_found() -> None:
    edits = edits_of(rich_cv())
    edits["certifications"][0]["date"] = "sometime"

    assert "sometime" in build_cv(edits).warnings[0]


# === properties ======================================================================


def _noise(rng: random.Random) -> Any:
    return rng.choice(
        [
            None,
            0,
            3.5,
            True,
            [],
            {},
            "",
            " ",
            "text",
            "a\nb",
            "• x",
            ["list"],
            [None, 3],
            {"k": "v"},
        ]
        + ["".join(rng.choices(string.printable + "çğıöşü•", k=rng.randint(0, 30)))]
    )


def test_whatever_is_typed_the_result_is_a_valid_cv_or_an_error() -> None:
    rng = random.Random(7)
    cv = rich_cv()
    accepted = refused = 0
    for _ in range(400):
        edits = copy.deepcopy(edits_of(cv))
        for _ in range(rng.randint(1, 6)):
            section = rng.choice(
                [
                    "contact",
                    "summary",
                    "skills",
                    "education",
                    "work_experience",
                    "projects",
                    "certifications",
                    "languages",
                ]
            )
            if section == "summary":
                edits["summary"] = _noise(rng)
            elif section == "contact":
                edits["contact"][rng.choice(list(edits["contact"]))] = _noise(rng)
            elif section == "skills":
                edits["skills"][rng.choice(list(edits["skills"]))] = _noise(rng)
            else:
                if rng.random() < 0.3:
                    edits[section] = _noise(rng)
                elif isinstance(edits[section], list) and edits[section]:
                    entry = rng.choice(edits[section])
                    if isinstance(entry, dict) and entry:
                        entry[rng.choice(list(entry))] = _noise(rng)
        result = build_cv(edits)
        if result.cv is None:
            assert result.errors
            refused += 1
        else:
            assert not result.errors
            CV.model_validate(result.cv)  # the backend would accept it
            assert set(result.cv) == set(CV.model_fields)
            accepted += 1
    assert accepted > 50 and refused > 20  # the test really saw both outcomes


# === small helpers ===================================================================


def test_the_headline_is_the_first_filled_identifying_field() -> None:
    spec = next(s for s in cv_edit.SECTIONS if s.key == "work_experience")

    assert cv_edit.headline({"company": "", "job_title": "Intern"}, spec) == "Intern"
    assert cv_edit.headline({"company": "Acme", "job_title": "Intern"}, spec) == "Acme"
    assert cv_edit.headline({"company": " "}, spec) == "(no name yet)"
    assert len(cv_edit.headline({"company": "x" * 200}, spec)) == 80


def test_the_changed_sections_are_named() -> None:
    before = rich_cv()
    after = copy.deepcopy(before)
    after["contact"]["email"] = "new@b.co"
    after["skills"]["soft_skills"].append("Focus")
    after["languages"] = []

    assert cv_edit.changed_sections(before, after) == ["Contact", "Skills", "Languages"]
    assert cv_edit.changed_sections(before, before) == []


def test_lines_to_text_and_skill_rows_are_inverses_of_what_the_form_reads() -> None:
    assert cv_edit.lines_to_text(["a", "b"]) == "a\nb"
    assert cv_edit.skill_rows(["a"]) == [{SKILL_COLUMN: "a"}]


# === boundaries and odd inputs (found by mutation testing) =================================


def test_every_limit_accepts_exactly_the_maximum() -> None:
    edits = edits_of(rich_cv())
    edits["contact"]["full_name"] = "n" * cv_edit.MAX_TEXT_CHARS
    edits["work_experience"][0]["company"] = "c" * cv_edit.MAX_TEXT_CHARS
    edits["skills"]["soft_skills"] = [{SKILL_COLUMN: "s" * cv_edit.MAX_SKILL_CHARS}]
    edits["languages"] = [{"name": f"L{i}", "proficiency": ""} for i in range(cv_edit.MAX_ENTRIES)]

    result = build_cv(edits)

    assert result.errors == [] and result.cv is not None


def test_the_contact_and_an_entry_field_refuse_one_character_too_many() -> None:
    edits = edits_of(rich_cv())
    edits["contact"]["location"] = "x" * (cv_edit.MAX_TEXT_CHARS + 1)
    edits["education"][0]["gpa"] = "x" * (cv_edit.MAX_TEXT_CHARS + 1)

    result = build_cv(edits)

    assert len(result.errors) == 2 and result.cv is None


def test_a_bullet_line_is_tidied_inside_too() -> None:
    edits = edits_of(rich_cv())
    edits["work_experience"][0]["bullet_points"] = "•  Built   a\tmodel  "

    cv = build_cv(edits).cv

    assert cv is not None and cv["work_experience"][0]["bullet_points"] == ["Built a model"]


def test_a_skill_written_in_capitals_is_the_same_skill() -> None:
    edits = edits_of(rich_cv())
    edits["skills"]["technical_skills"] = [{SKILL_COLUMN: "Python"}, {SKILL_COLUMN: "PYTHON"}]

    cv = build_cv(edits).cv

    assert cv is not None and cv["skills"]["technical_skills"] == ["Python"]


def test_list_fields_of_the_cv_ignore_items_that_are_not_texts() -> None:
    cv = rich_cv()
    cv["education"][0]["highlights"] = ["Honors", 5, None, ["x"]]

    assert draft_from_cv(cv)["education"][0]["highlights"] == ["Honors"]


def test_an_entry_with_only_bullet_points_is_not_thrown_away_silently() -> None:
    edits = edits_of(rich_cv())
    edits["work_experience"].append(
        {"company": "", "job_title": "", "bullet_points": "Did things", REMOVE: False}
    )

    result = build_cv(edits)

    assert result.cv is None and any("Work experience entry 2" in e for e in result.errors)


@pytest.mark.parametrize("date", ["20", "202", " 2020 ", "12345"])
def test_only_four_digit_years_count_as_years(date: str) -> None:
    problem = cv_edit.date_problem(date)

    assert (problem is None) == (date == " 2020 ")


def test_a_year_alone_is_compared_with_another_year() -> None:
    edits = edits_of(rich_cv())
    edits["education"][0]["start_date"] = "2023"
    edits["education"][0]["end_date"] = "2019"

    result = build_cv(edits)

    assert result.cv is not None and any("before" in w or "after" in w for w in result.warnings)


def test_the_same_year_and_month_is_not_a_warning() -> None:
    edits = edits_of(rich_cv())
    edits["education"][0]["start_date"] = "2020-05"
    edits["education"][0]["end_date"] = "2020-05"

    assert build_cv(edits).warnings == []


def test_a_year_is_not_after_the_months_of_the_same_year() -> None:
    edits = edits_of(rich_cv())
    edits["education"][0]["start_date"] = "2020"
    edits["education"][0]["end_date"] = "2020-01"

    assert build_cv(edits).warnings == []
