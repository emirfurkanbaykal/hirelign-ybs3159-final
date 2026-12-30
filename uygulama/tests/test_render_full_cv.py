"""S7-4: the Harvard PDF shows every section of the CV (summary list, leadership, references...).

Two layers: the HTML (no PDF engine needed) and the real PDF text (skipped where WeasyPrint cannot
load its native libraries). All data is fictional.
"""

import copy
import io
import re
from html import unescape
from typing import Any

import pdfplumber
import pytest

from app.schemas.cv import CV
from app.services.rendering import build_harvard_renderer
from app.services.rendering.labels import LABELS
from app.services.rendering.view import build_view, summary_points
from tests.pdf_engine import real_engine
from tests.preservation_samples import full_payload

SECTION_ORDER_EN = [
    "EDUCATION",
    "PROFESSIONAL EXPERIENCE",
    "PROJECTS",
    "LEADERSHIP AND VOLUNTEERING",
    "SKILLS",
    "CERTIFICATIONS",
    "LANGUAGES",
    "REFERENCES",
]


def payload() -> dict[str, Any]:
    data = copy.deepcopy(full_payload())
    data["summary"] = "Built payment APIs.\nCut hosting costs by 30%.\nLed a team of 4."
    data["work_experience"][0]["subtitle"] = "Platform team | Supervisor: Dr. X"
    data["skills"]["categories"] = [
        {"name": "Languages", "skills": ["Python"]},
        {"name": "Tools", "skills": ["Docker", "PostgreSQL"]},
    ]
    return data


def cv_of(**changes: Any) -> CV:
    return CV.model_validate(payload() | changes)


def html_of(cv: CV | None = None, **kwargs: Any) -> str:
    return build_harvard_renderer().render_html(cv or cv_of(), **kwargs)


def text_of(html: str) -> str:
    body = re.sub(r"</?(?:em|a|span)\b[^>]*>", "", html.split("<main>", 1)[1])  # inline tags
    return unescape(re.sub(r"<[^>]+>", "\n", body))


def lines_of(html: str) -> list[str]:
    return [" ".join(line.split()) for line in text_of(html).splitlines() if line.strip()]


def headings(html: str) -> list[str]:
    return [unescape(h) for h in re.findall(r"<h2>(.*?)</h2>", html)]


# === the summary is a real list =======================================================


def test_a_summary_of_several_points_is_a_real_list() -> None:
    html = html_of()

    block = html.split("<h2>Summary</h2>")[1].split("</section>")[0]
    assert block.count("<li>") == 3 and "<ul>" in block and "<p>" not in block
    assert "<li>Cut hosting costs by 30%.</li>" in block
    assert "•" not in block  # the list marker is the list's own, not text


def test_bullets_written_inline_become_points_too() -> None:
    cv = cv_of(summary="• Built APIs • Cut costs by 30%. ● Led a team")

    block = html_of(cv).split("<h2>Summary</h2>")[1].split("</section>")[0]

    assert [unescape(x) for x in re.findall(r"<li>(.*?)</li>", block)] == [
        "Built APIs",
        "Cut costs by 30%.",
        "Led a team",
    ]


def test_a_single_point_stays_a_paragraph() -> None:
    block = html_of(cv_of(summary="One paragraph, no list.")).split("<h2>Summary</h2>")[1]

    assert "<p>One paragraph, no list.</p>" in block.split("</section>")[0]
    assert "<ul>" not in block.split("</section>")[0]


def test_no_summary_means_no_summary_section() -> None:
    assert "<h2>Summary</h2>" not in html_of(cv_of(summary=None))


def test_a_summary_cannot_inject_markup() -> None:
    html = html_of(cv_of(summary="<script>alert(1)</script>\nSecond <b>point</b>"))

    assert "<script>" not in html and "&lt;script&gt;" in html and "<b>point" not in html


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (None, ()),
        ("", ()),
        ("One.", ("One.",)),
        ("One.\n\nTwo.\n", ("One.", "Two.")),
        ("• One • Two\n· Three", ("One", "Two", "Three")),
        ("  ▪ One  \n ‣ Two", ("One", "Two")),
        ("A - B – C", ("A - B – C",)),  # a dash is not a bullet
    ],
)
def test_summary_points(text: str | None, expected: tuple[str, ...]) -> None:
    assert summary_points(text) == expected


# === the new sections =================================================================


def test_the_sections_come_in_the_harvard_order_with_references_last() -> None:
    found = [h.upper() for h in headings(html_of())]

    assert found == ["SUMMARY", *SECTION_ORDER_EN]


def test_leadership_and_volunteering_shows_organization_role_dates_and_points() -> None:
    lines = lines_of(html_of())

    assert "Example Robotics Club" in lines
    assert "Vice President | Sep 2018 – Jun 2019" in lines
    assert "Organized 3 workshops for 80 students." in lines


def test_a_leadership_entry_with_only_a_role_is_headed_by_the_role() -> None:
    cv = cv_of(leadership_and_volunteering=[{"role": "Volunteer"}])

    html = html_of(cv)

    assert "<h3>Volunteer</h3>" in html


def test_projects_show_role_supervisor_dates_and_technologies() -> None:
    lines = lines_of(html_of())

    assert "Bike Demand Forecast" in lines
    assert "Team lead, Prof. Example Person | Feb 2020 – Jun 2020" in lines
    assert "Technologies: Python, scikit-learn" in lines
    assert "Open Source Cli" in lines and "Mar 2021" in lines  # a single date stands bare


def test_a_project_without_the_new_fields_looks_as_before() -> None:
    cv = cv_of(projects=[{"name": "Plain", "technologies": ["Go"], "description": "Text."}])

    lines = lines_of(html_of(cv))

    assert lines[lines.index("Plain") + 1 :][:2] == ["Technologies: Go", "Text."]


def test_a_position_subtitle_is_printed_under_its_details() -> None:
    lines = lines_of(html_of())

    at = lines.index("Backend Developer | Sep 2022 – Present")
    assert lines[at + 1] == "Platform team | Supervisor: Dr. X"


def test_skills_are_grouped_and_what_no_group_holds_comes_last() -> None:
    lines = lines_of(html_of())

    start = lines.index("Languages: Python")
    assert lines[start : start + 4] == [
        "Languages: Python",
        "Tools: Docker, PostgreSQL",
        "Other: FastAPI",
        "Soft skills: Teamwork",
    ]
    assert not any(line.startswith("Technical skills:") for line in lines)


def test_without_groups_the_skills_are_one_list_as_before() -> None:
    data = payload()
    del data["skills"]["categories"]

    lines = lines_of(html_of(CV.model_validate(data)))

    assert "Technical skills: Python, FastAPI, PostgreSQL, Docker" in lines
    assert "Soft skills: Teamwork" in lines


def test_every_skill_of_the_cv_is_printed() -> None:
    cv = cv_of()
    text = text_of(html_of(cv))

    for skill in [*cv.skills.technical_skills, *cv.skills.soft_skills]:
        assert skill in text


def test_the_headings_are_in_both_languages() -> None:
    turkish = html_of(language="tr")

    assert LABELS["tr"].leadership.upper() in [h.upper() for h in headings(turkish)]
    assert LABELS["tr"].references.upper() in [h.upper() for h in headings(turkish)]
    assert "Diğer: FastAPI" in lines_of(turkish)
    for field in ("leadership", "references", "other_skills"):
        assert getattr(LABELS["en"], field) != getattr(LABELS["tr"], field)


# === references: verbatim, last, and optional =========================================


def test_references_are_printed_exactly_as_the_cv_has_them() -> None:
    lines = lines_of(html_of())

    assert "Ada Example" in lines
    assert "Engineering Manager, Globex Ltd | ada.example@example.com | +90 555 000 00 01" in lines
    assert "Ben Sample" in lines and "Professor, Ornek University" in lines


def test_references_are_the_last_section() -> None:
    html = html_of()

    assert html.rindex("<h2>References</h2>") > html.rindex("<h2>Languages</h2>")
    assert html.index("Ada Example") > html.rindex("<h2>Languages</h2>")


def test_references_can_be_left_out() -> None:
    html = html_of(include_references=False)

    assert "<h2>References</h2>" not in html
    for text in ("Ada Example", "ada.example@example.com", "Ben Sample", "555 000 00 01"):
        assert text not in html
    assert "<h2>Languages</h2>" in html  # nothing else is touched


def test_leaving_the_references_out_changes_nothing_else() -> None:
    with_refs = html_of()
    without = html_of(include_references=False)

    cut = with_refs.index("<section>\n<h2>References</h2>")
    assert without.replace("</main>", "").rstrip().startswith(with_refs[:cut].rstrip())


def test_the_flag_is_true_by_default_and_means_nothing_without_references() -> None:
    cv = cv_of(references=[])

    assert html_of(cv) == html_of(cv, include_references=False)
    assert "<h2>References</h2>" in html_of()
    assert "<h2>References</h2>" in html_of(include_references=True)


def test_references_are_escaped_not_rewritten() -> None:
    cv = cv_of(references=[{"name": "A <b>&</b> B", "title": 'R&D "lead"'}])

    html = html_of(cv)

    assert "<b>" not in html
    assert "A &lt;b&gt;&amp;&lt;/b&gt; B" in html
    assert "R&amp;D &#34;lead&#34;" in html or "R&amp;D &quot;lead&quot;" in html


def test_the_view_leaves_references_out_on_request() -> None:
    cv = cv_of()

    assert build_view(cv, "en").sections[-1].title == "References"
    assert build_view(cv, "en", include_references=False).sections[-1].title == "Languages"


# === the real PDF =====================================================================


def pdf_text(cv: CV, *, include_references: bool = True, language: str = "en") -> str:
    html = build_harvard_renderer().render_html(
        cv, language=language, include_references=include_references  # type: ignore[arg-type]
    )
    data = real_engine().html_to_pdf(html)
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def test_the_extracted_pdf_text_has_every_section_and_value() -> None:
    text = pdf_text(cv_of())

    for heading in ["SUMMARY", *SECTION_ORDER_EN]:
        assert heading in text
    for expected in (
        "Cut hosting costs by 30%.",
        "Example Robotics Club",
        "Vice President | Sep 2018 – Jun 2019",
        "Team lead, Prof. Example Person | Feb 2020 – Jun 2020",
        "Platform team | Supervisor: Dr. X",
        "Languages: Python",
        "Other: FastAPI",
        "Ada Example",
        "ada.example@example.com",
    ):
        assert expected in text


def test_the_summary_points_are_separate_lines_in_the_pdf() -> None:
    lines = pdf_text(cv_of()).splitlines()

    at = lines.index("SUMMARY")
    assert lines[at + 1 : at + 4] == [
        "• Built payment APIs.",
        "• Cut hosting costs by 30%.",
        "• Led a team of 4.",
    ]


def test_the_references_flag_decides_whether_the_pdf_holds_them() -> None:
    cv = cv_of()

    with_refs, without = pdf_text(cv), pdf_text(cv, include_references=False)

    assert "REFERENCES" in with_refs and "Ben Sample" in with_refs
    assert "REFERENCES" not in without and "Ben Sample" not in without
    assert "ada.example@example.com" not in without


def test_the_turkish_pdf_has_turkish_headings() -> None:
    text = pdf_text(cv_of(), language="tr")

    assert "LİDERLİK VE GÖNÜLLÜLÜK" in text or "LIDERLIK VE GÖNÜLLÜLÜK" in text.upper()
    assert "REFERANSLAR" in text


def test_the_pdf_has_one_column_and_no_images() -> None:
    html = html_of()
    data = real_engine().html_to_pdf(html)

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            assert page.images == []
            words = page.extract_words()
            left = min(word["x0"] for word in words)
            assert all(word["x0"] >= left - 1 for word in words)
    assert not re.search(r"<img|<table|<svg", html)


# === a long CV: a heading never ends a page ===========================================


def long_payload() -> dict[str, Any]:
    data = payload()
    data["work_experience"] = [
        {
            "company": f"Company {n:02d}",
            "job_title": f"Role {n:02d}",
            "start_date": "2010-01",
            "end_date": "2012-01",
            "bullet_points": [
                f"Entry {n:02d} bullet {b} " + "does some work " * 4 for b in range(5)
            ],
        }
        for n in range(1, 9)
    ]
    data["leadership_and_volunteering"] = [
        {
            "organization": f"Club {n:02d}",
            "role": f"Member {n:02d}",
            "start_date": "2015-01",
            "bullet_points": [
                f"Club {n:02d} point {b} " + "organized things " * 4 for b in range(3)
            ],
        }
        for n in range(1, 9)
    ]
    data["projects"] = [
        {
            "name": f"Project {n:02d}",
            "role": "Developer",
            "start_date": "2018-01",
            "end_date": "2018-06",
            "bullet_points": [f"Project {n:02d} point " + "built things " * 5],
        }
        for n in range(1, 8)
    ]
    data["references"] = [
        {"name": f"Reference {n:02d}", "title": "Manager", "email": f"ref{n}@example.com"}
        for n in range(1, 9)
    ]
    return data


def test_no_page_of_a_long_cv_ends_with_a_heading() -> None:
    cv = CV.model_validate(long_payload())
    html = build_harvard_renderer().render_html(cv)
    data = real_engine().html_to_pdf(html)
    heading_texts = {unescape(h).upper() for h in re.findall(r"<h2>(.*?)</h2>", html)}
    heading_texts |= {unescape(h) for h in re.findall(r"<h3>(.*?)</h3>", html)}

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        pages = list(pdf.pages)
        assert len(pages) >= 3  # the CV really is long
        for page in pages:
            lines = [line for line in (page.extract_text() or "").splitlines() if line.strip()]
            assert lines[-1].strip() not in heading_texts, lines[-1]
            assert lines[0].strip() not in {"•"}  # a page does not start with a stray marker


def test_a_long_cv_keeps_every_reference_and_leadership_entry_in_the_pdf() -> None:
    text = pdf_text(CV.model_validate(long_payload()))

    for n in range(1, 9):
        assert f"Reference {n:02d}" in text and f"Club {n:02d}" in text


# === the view: exactly one of paragraph / list ========================================


def test_the_view_holds_either_one_paragraph_or_a_list_never_both() -> None:
    several = build_view(cv_of(), "en")
    single = build_view(cv_of(summary="Just one."), "en")
    none = build_view(cv_of(summary=None), "en")

    assert several.summary is None and len(several.summary_points) == 3
    assert single.summary == "Just one." and single.summary_points == ()
    assert none.summary is None and none.summary_points == ()


def test_when_the_groups_hold_every_skill_there_is_no_empty_other_line() -> None:
    data = payload()
    data["skills"]["categories"] = [
        {"name": "Backend", "skills": ["Python", "FastAPI"]},
        {"name": "Data", "skills": ["PostgreSQL", "Docker"]},
    ]

    lines = lines_of(html_of(CV.model_validate(data)))

    assert "Backend: Python, FastAPI" in lines and "Data: PostgreSQL, Docker" in lines
    assert not any(line.startswith("Other") for line in lines)
    assert "Soft skills: Teamwork" in lines
