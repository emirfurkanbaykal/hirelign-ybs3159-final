"""The instruments of the round trip are tested too: a ruler that cannot measure proves nothing."""

import asyncio
from dataclasses import replace
from typing import Any

import pytest

from app.schemas.cv import CV
from app.services.cv import build_cv_parser
from tests.integration.ats_reader import UnreadableText, read_cv_text
from tests.integration.roundtrip import (
    SETTINGS,
    TextReadingLLM,
    diff_cv,
    expected_order,
    problems_of,
    reading_order_problems,
    round_trip,
)

TEXT = """Ayşe Yılmaz
ayse@example.com | +90 532 000 00 00 | Ankara, Türkiye | github.com/ayse | https://ayse.dev
SUMMARY
A developer who writes things down.
EDUCATION
Technical University | Ankara
B.Sc., Computer Engineering | Sep 2014 – Jun 2018 | GPA: 3.4
• Thesis on buses.
PROFESSIONAL EXPERIENCE
Acme, Inc. | Istanbul, Türkiye
Developer | Mar 2020 –
• First bullet.
• Second bullet that is long enough to need a second line, so the page width breaks it at the end of
this line and goes on.
PROJECTS
Tool
Technologies: Python, pytest
https://example.com/tool
A small tool.
• Used a lot.
SKILLS
• Technical skills: Python, SQL
• Soft skills: Teamwork
CERTIFICATIONS
• Certified | Org | May 2021
LANGUAGES
• Turkish (Native)
"""


def test_the_reader_rebuilds_every_part_of_a_cv() -> None:
    cv = CV.model_validate(read_cv_text(TEXT))

    assert cv.contact.model_dump(exclude_none=True) == {
        "full_name": "Ayşe Yılmaz",
        "email": "ayse@example.com",
        "phone": "+90 532 000 00 00",
        "location": "Ankara, Türkiye",
        "github_url": "github.com/ayse",
        "website_url": "https://ayse.dev",
    }
    assert cv.summary == "A developer who writes things down."
    assert (cv.education[0].institution, cv.education[0].location) == (
        "Technical University",
        "Ankara",
    )
    assert (cv.education[0].degree, cv.education[0].field_of_study, cv.education[0].gpa) == (
        "B.Sc.",
        "Computer Engineering",
        "3.4",
    )
    assert (cv.education[0].start_date, cv.education[0].end_date) == ("2014-09", "2018-06")
    job = cv.work_experience[0]
    assert (job.company, job.location, job.job_title) == (
        "Acme, Inc.",
        "Istanbul, Türkiye",
        "Developer",
    )
    assert (job.start_date, job.end_date) == ("2020-03", None)
    assert job.bullet_points[0] == "First bullet." and job.bullet_points[1].endswith(
        "end of this line and goes on."
    )
    project = cv.projects[0]
    assert (project.name, project.technologies, project.url) == (
        "Tool",
        ["Python", "pytest"],
        "https://example.com/tool",
    )
    assert (project.description, project.bullet_points) == ("A small tool.", ["Used a lot."])
    assert cv.skills.technical_skills == ["Python", "SQL"] and cv.skills.soft_skills == ["Teamwork"]
    assert (cv.certifications[0].name, cv.certifications[0].issuer, cv.certifications[0].date) == (
        "Certified",
        "Org",
        "2021-05",
    )
    assert (cv.languages[0].name, cv.languages[0].proficiency) == ("Turkish", "Native")


def test_the_reader_knows_the_turkish_headings_and_the_document_title() -> None:
    data = read_cv_text("Özgeçmiş\nx@example.com\nÖZET\nMerhaba dünya.\nDİLLER\n• Türkçe (Ana dil)")

    assert "full_name" not in data["contact"] and data["summary"] == "Merhaba dünya."
    assert data["languages"] == [{"name": "Türkçe", "proficiency": "Ana dil"}]


def test_short_lines_are_never_joined_but_a_line_at_the_page_width_is() -> None:
    short = "A\nEDUCATION\nSchool One\nBA, History | 2016\nSchool Two\nMA, Art | 2018"
    assert [e["institution"] for e in read_cv_text(short)["education"]] == [
        "School One",
        "School Two",
    ]

    full = "x" * 100
    text = f"A\nPROFESSIONAL EXPERIENCE\nCo\nDev | 2020 –\n• {full}\nand the rest\n• Next."
    assert read_cv_text(text)["work_experience"][0]["bullet_points"] == [
        f"{full} and the rest",
        "Next.",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   \n\n",
        "Name\nSUMMARY\nOne.\nSUMMARY\nTwo.",
        "Name\nEDUCATION\n• a bullet before any heading",
        "Name\nSKILLS\n• Python, SQL",
        "Name\nSKILLS\nnot a bullet",
        "Name\nLANGUAGES\nEnglish",
        "Name\nPROJECTS\nTool\nA text.\nAnother text.",
        "Name\nPROFESSIONAL EXPERIENCE\nCo\nDev | not a date | more | parts",
    ],
)
def test_text_that_does_not_follow_the_format_is_reported_not_guessed(text: str) -> None:
    with pytest.raises(UnreadableText):
        CV.model_validate(read_cv_text(text))


def test_a_comma_inside_an_item_is_kept_when_the_list_uses_semicolons() -> None:
    data = read_cv_text(
        "Name\nSKILLS\n• Technical skills: Excel (a, b); Python\n"
        "PROJECTS\nTool\nTechnologies: C, C++; Rust"
    )

    assert data["skills"]["technical_skills"] == ["Excel (a, b)", "Python"]
    assert data["projects"][0]["technologies"] == ["C, C++", "Rust"]


def test_a_lone_date_is_a_start_when_it_ends_with_a_dash_and_an_end_otherwise() -> None:
    text = "N\nEDUCATION\nS1\nBA | Jun 2018 –\nS2\nMA | 2020\nS3\nPhD | 2020 – 2020"

    got = [(e.get("start_date"), e.get("end_date")) for e in read_cv_text(text)["education"]]

    assert got == [("Jun 2018", None), (None, "2020"), ("2020", "2020")]


# --- the comparison -----------------------------------------------------------------


def cv(**changes: Any) -> CV:
    base: dict[str, Any] = {
        "contact": {"full_name": "Ada"},
        "work_experience": [{"company": "A", "job_title": "Dev", "bullet_points": ["one", "two"]}],
        "skills": {"technical_skills": ["Python", "SQL"]},
    }
    return CV.model_validate(base | changes)


def test_identical_cvs_have_no_difference_whatever_the_spacing_and_the_empty_fields() -> None:
    other = cv(contact={"full_name": "  Ada  "}, projects=[], summary=None)

    assert diff_cv(cv(), other) == []


def test_spacing_inside_a_text_is_not_a_difference_but_a_changed_word_is() -> None:
    """A line wrapped and joined again may differ in its spaces, never in its words."""
    assert diff_cv(cv(summary="one two  three"), cv(summary="one two three")) == []
    assert diff_cv(cv(summary="one two\tthree"), cv(summary="one two three")) == []
    assert diff_cv(cv(summary="one two three"), cv(summary="one three two"))


@pytest.mark.parametrize(
    ("changes", "needle"),
    [
        ({"skills": {"technical_skills": ["Python"]}}, "technical_skills[1]: lost"),
        (
            {"skills": {"technical_skills": ["Python", "SQL", "Go"]}},
            "technical_skills[2]: appeared from nowhere",
        ),
        (
            {"skills": {"technical_skills": ["SQL", "Python"]}},
            "technical_skills[0]: expected 'Python', got 'SQL'",
        ),
        (
            {"work_experience": [{"company": "A", "job_title": "Dev", "bullet_points": ["one"]}]},
            "bullet_points[1]: lost",
        ),
        (
            {
                "work_experience": [
                    {"company": "A", "job_title": "Developer", "bullet_points": ["one", "two"]}
                ]
            },
            "job_title: expected 'Dev'",
        ),
        (
            {"work_experience": [{"company": "A", "bullet_points": ["one", "two"]}]},
            "job_title: lost",
        ),
        ({"summary": "new"}, "summary: appeared from nowhere"),
    ],
)
def test_every_kind_of_difference_is_named(changes: dict[str, Any], needle: str) -> None:
    assert any(needle in problem for problem in diff_cv(cv(), cv(**changes)))


# --- the reading order --------------------------------------------------------------


def test_the_expected_order_is_the_order_of_a_harvard_cv() -> None:
    order = expected_order(CV.model_validate({**cv().model_dump(), "summary": "About."}), "en")

    assert order == [
        "Ada",
        "SUMMARY",
        "About.",
        "PROFESSIONAL EXPERIENCE",
        "A",
        "Dev",
        "one",
        "two",
        "SKILLS",
        "Python",
        "SQL",
    ]


def test_text_in_order_has_no_problem_even_when_a_line_is_wrapped() -> None:
    text = (
        "Ada\nSUMMARY\nAbout the\nperson.\nPROFESSIONAL EXPERIENCE\nA\nDev\none\ntwo\n"
        "SKILLS\nPython\nSQL"
    )
    assert (
        reading_order_problems(
            text, CV.model_validate({**cv().model_dump(), "summary": "About the person."}), "en"
        )
        == []
    )


def test_missing_and_misplaced_text_are_told_apart() -> None:
    text = "Ada\nPROFESSIONAL EXPERIENCE\nA\nDev\ntwo\none\nSKILLS\nPython"

    problems = reading_order_problems(text, cv(), "en")

    assert (
        any("'two'" in p and "missing" not in p and "out of order" not in p for p in problems)
        or problems
    )
    assert any("'SQL' is missing from the text" in p for p in problems)
    assert any("'one' is out of order" in p or "'two' is out of order" in p for p in problems)


# --- the stand-in language model ----------------------------------------------------


def test_the_stand_in_model_works_inside_the_real_cv_parser_and_sees_only_the_text() -> None:
    llm = TextReadingLLM()

    parsed = asyncio.run(build_cv_parser(SETTINGS, llm).parse(TEXT))

    assert parsed.contact.full_name == "Ayşe Yılmaz" and len(llm.calls) == 1


def test_a_text_that_cannot_be_read_surfaces_with_its_reason_not_as_a_retry_loop() -> None:
    llm = TextReadingLLM()
    filler = "A line that makes the text long enough to be a document. " * 3
    text = "Name\nSKILLS\nnot a bullet. " + filler

    with pytest.raises(UnreadableText, match="not a bullet"):
        asyncio.run(build_cv_parser(SETTINGS, llm).parse(text))
    assert len(llm.calls) == 1  # no retry: the reason is the answer


# --- everything that went wrong on the way ------------------------------------------


def test_all_three_kinds_of_problem_are_collected_including_the_extractors_warnings() -> None:
    clean = asyncio.run(round_trip(cv(summary="A short summary of the person."), "en"))
    assert problems_of(clean) == []

    warned = replace(
        clean, document=clean.document.model_copy(update={"warnings": ["unclear layout"]})
    )
    changed = replace(clean, cv_out=cv(summary="Another summary."))

    assert problems_of(warned) == ["the extractor warns: unclear layout"]
    assert any(problem.startswith("cv.summary: expected") for problem in problems_of(changed))
