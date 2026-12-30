"""Tests for the Harvard template: one column, semantic tags, no graphics, faithful content."""

import copy
from pathlib import Path
from typing import Any

import pytest

from app.core.rendering import CVRenderer, RenderingError
from app.schemas.cv import CV
from app.services.rendering import HarvardHtmlRenderer, build_harvard_renderer
from app.services.skills.evidence import strings_of
from scripts.render_cv import SAMPLE_CV
from tests.golden_set.loader import bundled_golden_set
from tests.html_tools import parse

RENDERER = build_harvard_renderer()
MOCK = CV.model_validate(SAMPLE_CV)


def render(cv: CV = MOCK, language: Any = "en") -> str:
    return RENDERER.render_html(cv, language=language)


def flat(text: str) -> str:
    return " ".join(text.split())


# === AC1: a single column, no tables, sidebars or grids ===============================

FORBIDDEN_LAYOUT_TAGS = {
    "table",
    "thead",
    "tbody",
    "tr",
    "td",
    "th",
    "aside",
    "nav",
    "iframe",
    "object",
    "frame",
    "frameset",
    "form",
    "dl",
}


def test_the_document_has_no_table_sidebar_or_form() -> None:
    names = set(parse(render()).names())

    assert not names & FORBIDDEN_LAYOUT_TAGS


def test_the_body_is_one_flow_of_header_and_main_with_sections_inside() -> None:
    document = parse(render())

    assert document.names().count("header") == 1 and document.names().count("main") == 1
    assert set(document.names()) <= {
        "html", "head", "meta", "title", "style", "body", "header", "main", "section",
        "article", "h1", "h2", "h3", "p", "ul", "li", "em", "a", "span",
    }  # fmt: skip


def test_no_element_carries_a_layout_class_or_an_inline_style() -> None:
    document = parse(render())

    classes = {attrs["class"] for _, attrs in document.tags if "class" in attrs}
    assert classes <= {"contact", "entry", "meta", "nowrap"}
    assert not any("style" in attrs for tag, attrs in document.tags if tag != "style")


def test_lists_are_never_nested() -> None:
    assert parse(render()).max_list_depth == 1


def test_the_document_is_well_formed() -> None:
    assert parse(render()).errors == []


# === AC2: no graphics, standard serif =================================================


def test_there_is_no_image_icon_picture_or_rating_bar() -> None:
    document = parse(render())

    assert not set(document.names()) & {
        "img",
        "svg",
        "picture",
        "canvas",
        "video",
        "audio",
        "i",
        "meter",
        "progress",
        "figure",
        "map",
    }
    assert not any("src" in attrs or "srcset" in attrs for _, attrs in document.tags)


def test_no_external_file_is_loaded() -> None:
    document = parse(render())
    html = render()

    assert "link" not in document.names() and "script" not in document.names()
    assert "@import" not in html and "url(" not in html and "@font-face" not in html
    assert "fonts.googleapis" not in html and "cdn" not in html.lower()


def test_the_only_links_are_the_candidates_own_contact_and_project_links() -> None:
    document = parse(render())

    hrefs = [attrs["href"] for tag, attrs in document.tags if tag == "a"]
    assert hrefs == [
        "mailto:ayse.yilmaz@example.com",
        "https://linkedin.com/in/ayse-yilmaz-example",
        "https://github.com/ayse-example",
        "https://github.com/ayse-example/invoice-parser",
    ]


def test_the_style_sheet_is_inlined_once() -> None:
    html = render()

    assert html.count("<style>") == 1 and "@page" in html and "serif" in html
    assert '"Times New Roman"' in html and "&#34;" not in html  # the style sheet is not escaped


# === AC4: semantic tags ===============================================================


def test_the_name_is_the_one_h1() -> None:
    document = parse(render())

    assert document.names().count("h1") == 1 and document.of("h1") == ["Ayşe Yılmaz"]
    assert document.title == "Ayşe Yılmaz"


def test_sections_are_h2_in_harvard_order() -> None:
    assert parse(render()).of("h2") == [
        "Summary", "Education", "Professional Experience", "Projects", "Skills",
        "Certifications", "Languages",
    ]  # fmt: skip


def test_every_entry_is_an_article_with_an_h3_and_the_headings_never_skip_a_level() -> None:
    document = parse(render())
    levels = [int(tag[1]) for tag in document.names() if tag in {"h1", "h2", "h3"}]

    assert document.names().count("article") == document.names().count("h3") == 2 + 3 + 4
    assert all(later - earlier <= 1 for earlier, later in zip(levels, levels[1:], strict=False))
    assert levels[0] == 1


def test_bullet_points_are_list_items_one_for_one() -> None:
    document = parse(render())

    bullets = sum(len(p["bullet_points"]) for p in SAMPLE_CV["work_experience"])
    bullets += sum(len(p.get("bullet_points", [])) for p in SAMPLE_CV["projects"])
    bullets += sum(len(e.get("highlights", [])) for e in SAMPLE_CV["education"])
    lines = (
        2 + len(SAMPLE_CV["certifications"]) + len(SAMPLE_CV["languages"])
    )  # skill lines, certificates, languages
    assert document.names().count("li") == bullets + lines
    assert document.names().count("ul") >= 3


def test_the_language_of_the_document_is_declared() -> None:
    assert '<html lang="en">' in render() and '<html lang="tr">' in render(language="tr")


# === the text is the CVs, in the CVs order ============================================


def test_every_text_of_the_cv_is_in_the_document() -> None:
    text = flat(parse(render()).body_text())

    skipped = {
        "2014-09",
        "2018-06",
        "2010",
        "2014",
        "2022-09",
        "Present",
        "2020-03",
        "2022-08",
        "2018-07",
        "2020-02",
        "2021-05",
        "2020",
    }
    for value in strings_of(SAMPLE_CV):
        if value not in skipped:
            assert flat(value) in text, value


def test_the_order_of_the_text_is_the_order_of_the_cv() -> None:
    text = flat(parse(render()).body_text())
    markers = [
        "Ayşe Yılmaz",
        "Backend developer with six years",
        "Education",
        "Middle East Technical University",
        "Ankara Science High School",
        "Professional Experience",
        "Globex Ltd",
        "Acme Corp",
        "Initech Yazılım",
        "Projects",
        "Open-source invoice parser",
        "Kitchen inventory app",
        "Skills",
        "Technical skills: Python",
        "Certifications",
        "AWS Certified",
        "Languages",
        "Turkish (Native)",
    ]

    positions = [text.index(marker) for marker in markers]

    assert positions == sorted(positions)


def test_the_positions_keep_their_order_and_nothing_is_reordered_by_date() -> None:
    cv = CV.model_validate(
        SAMPLE_CV | {"work_experience": list(reversed(SAMPLE_CV["work_experience"]))}
    )

    headings = parse(render(cv)).of("h3")

    assert headings.index("Initech Yazılım A.Ş. | Ankara") < headings.index("Globex Ltd | Ankara")


def test_nothing_is_added_that_the_cv_does_not_say() -> None:
    text = parse(render()).body_text()

    for junk in ("None", "null", "undefined", "{{", "}}", "{%", "TODO", "lorem"):
        assert junk not in text


def test_dates_and_details_are_written_plainly() -> None:
    html = render()

    assert "Sep 2022 – Present" in html and "Mar 2020 – Aug 2022" in html
    assert "GPA: 3.42 / 4.00" in html and "Sep 2014 – Jun 2018" in html
    assert "<em>Senior Backend Developer</em> | Sep 2022 – Present" in html


def test_certificates_languages_and_skills_are_listed_with_their_details() -> None:
    items = parse(render()).of("li")

    assert "AWS Certified Cloud Practitioner | Amazon Web Services | May 2021" in items
    assert "Professional Scrum Master I | Scrum.org | 2020" in items
    assert "English (Fluent)" in items and "German (Basic)" in items
    assert "Technical skills: Python, FastAPI, PostgreSQL, Docker, pytest, Git, SQL" in items
    assert "Soft skills: Teamwork, Mentoring, Technical writing" in items


def test_turkish_characters_survive() -> None:
    document = parse(render(language="tr"))

    assert "Ayşe Yılmaz" in document.title and "Initech Yazılım A.Ş. | Ankara" in document.of("h3")
    assert 'charset="utf-8"' in render()


def test_turkish_headings_and_months() -> None:
    html = render(language="tr")

    assert parse(html).of("h2") == [
        "Özet",
        "Eğitim",
        "Deneyim",
        "Projeler",
        "Beceriler",
        "Sertifikalar",
        "Diller",
    ]
    assert (
        "Eyl 2022 – Devam ediyor" in html
        and "Teknik beceriler: Python" in html
        and "Not ortalaması: 3.42" in html
    )


# === missing parts: nothing empty is drawn ============================================


def test_a_cv_with_only_a_name_has_no_empty_section_and_no_empty_contact_line() -> None:
    document = parse(render(CV.model_validate({"contact": {"full_name": "Ayşe Yılmaz"}})))

    assert document.of("h1") == ["Ayşe Yılmaz"] and "h2" not in document.names()
    assert "p" not in document.names() and document.errors == []


def test_a_cv_with_nothing_still_has_one_h1() -> None:
    document = parse(render(CV()))

    assert document.of("h1") == ["Curriculum Vitae"] and parse(render(CV(), language="tr")).of(
        "h1"
    ) == ["Özgeçmiş"]
    assert "h2" not in document.names()


def test_a_section_with_no_content_is_left_out() -> None:
    cv = CV.model_validate(
        SAMPLE_CV | {"projects": [], "certifications": [], "languages": [], "summary": None}
    )

    assert parse(render(cv)).of("h2") == ["Education", "Professional Experience", "Skills"]


def test_an_education_with_only_a_degree_gets_a_heading_not_an_empty_one() -> None:
    cv = CV.model_validate(
        {"education": [{"degree": "B.Sc."}], "work_experience": [{"job_title": "Developer"}]}
    )

    document = parse(render(cv))

    assert document.of("h3") == ["B.Sc.", "Developer"] and "" not in document.of("h3")
    assert "meta" not in {attrs.get("class") for _, attrs in document.tags}


def test_a_position_without_a_company_shows_its_title_as_the_heading() -> None:
    cv = CV.model_validate(
        {
            "work_experience": [
                {"job_title": "Developer", "start_date": "2020-01", "end_date": "2021-01"}
            ]
        }
    )

    html = render(cv)

    assert "<h3>Developer</h3>" in html and "Jan 2020 – Jan 2021" in html


def test_a_project_with_a_link_and_no_text() -> None:
    cv = CV.model_validate({"projects": [{"name": "Tool", "url": "github.com/x/tool"}]})

    assert '<a href="https://github.com/x/tool">github.com/x/tool</a>' in render(cv)


# === a CV is untrusted text ===========================================================

ATTACK = "<script>alert(1)</script>\"><img src=x onerror=alert(1)> & ' <b>bold</b>"


def attacked() -> CV:
    return CV.model_validate(
        {
            "contact": {
                "full_name": ATTACK,
                "email": 'x@y.com"><script>alert(2)</script>',
                "website_url": 'https://evil.example/"><script>alert(3)</script>',
                "github_url": "javascript:alert(4)",
                "linkedin_url": "data:text/html;base64,PHNjcmlwdD4=",
            },
            "summary": ATTACK,
            "work_experience": [
                {"company": ATTACK, "job_title": ATTACK, "bullet_points": [ATTACK]}
            ],
            "projects": [{"name": ATTACK, "url": "javascript:alert(5)", "technologies": [ATTACK]}],
            "skills": {"technical_skills": [ATTACK]},
            "certifications": [{"name": ATTACK}],
            "languages": [{"name": ATTACK}],
        }
    )


def test_text_is_escaped_everywhere() -> None:
    html = render(attacked())
    document = parse(html)

    assert not set(document.names()) & {"script", "img", "b", "iframe"}
    assert not any(key.startswith("on") for _, attrs in document.tags for key in attrs)
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html and "<script>" not in html


def test_dangerous_links_stay_plain_text() -> None:
    document = parse(render(attacked()))

    assert [attrs["href"] for tag, attrs in document.tags if tag == "a"] == []
    assert (
        "javascript:alert(4)" in document.body_text() and "data:text/html" in document.body_text()
    )


def test_text_that_looks_like_the_end_of_the_style_sheet_cannot_break_out() -> None:
    cv = CV.model_validate({"summary": "</style><script>alert(1)</script>"})

    html = render(cv)

    assert html.count("</style>") == 1 and "<script>" not in html


# === long texts, many entries, determinism ============================================


def test_very_long_texts_and_many_entries_render_in_order() -> None:
    long_word = "x" * 500
    cv = CV.model_validate(
        {
            "work_experience": [
                {
                    "company": f"Company {n}",
                    "job_title": "Dev",
                    "bullet_points": [f"Item {n} {long_word} " + "text " * 400],
                }
                for n in range(60)
            ]
        }
    )

    document = parse(render(cv))

    assert document.names().count("article") == 60 and document.errors == []
    assert document.of("h3")[:3] == ["Company 0", "Company 1", "Company 2"]


def test_the_same_cv_always_gives_the_same_document_and_is_not_changed() -> None:
    cv = copy.deepcopy(MOCK)
    before = cv.model_dump()

    first = render(cv)

    assert render(cv) == first and cv.model_dump() == before


def test_all_the_golden_cvs_render_completely() -> None:
    for case in bundled_golden_set().cases:
        document = parse(render(case.cv))
        text = flat(document.body_text())

        assert document.names().count("h1") == 1 and document.errors == [], case.id
        assert all(
            flat(b) in text for p in case.cv.work_experience for b in p.bullet_points
        ), case.id
        assert all(flat(s) in text for s in case.cv.skills.technical_skills), case.id
        assert "h2" in document.names() and "" not in document.of("h2") + document.of("h3"), case.id


# === the renderer itself ==============================================================


def test_the_renderer_satisfies_the_interface() -> None:
    assert isinstance(RENDERER, CVRenderer) and isinstance(RENDERER, HarvardHtmlRenderer)


def test_a_missing_template_directory_is_a_rendering_error(tmp_path: Path) -> None:
    with pytest.raises(RenderingError, match="could not be loaded"):
        HarvardHtmlRenderer(tmp_path / "nowhere")


def test_a_template_with_a_misspelled_variable_fails_loudly(tmp_path: Path) -> None:
    (tmp_path / "style.css").write_text("body {}", encoding="utf-8")
    (tmp_path / "harvard.html").write_text("<p>{{ cv.titel }}</p>", encoding="utf-8")

    with pytest.raises(RenderingError, match="could not be rendered"):
        HarvardHtmlRenderer(tmp_path).render_html(MOCK)


def test_a_style_sheet_that_could_close_its_tag_is_refused(tmp_path: Path) -> None:
    (tmp_path / "style.css").write_text("body {} </style><script>x</script>", encoding="utf-8")
    (tmp_path / "harvard.html").write_text("<style>{{ css | safe }}</style>", encoding="utf-8")

    with pytest.raises(RenderingError, match="closing style tag"):
        HarvardHtmlRenderer(tmp_path)


# === a plain-text reader must be able to tell the fields apart (card S4-3) ========================


def test_a_name_and_its_place_are_separated_by_a_pipe_never_by_the_comma_inside_them() -> None:
    cv = CV.model_validate(
        {
            "education": [
                {
                    "institution": "University of California, Berkeley",
                    "location": "Berkeley, California, USA",
                    "degree": "MSc",
                }
            ],
            "work_experience": [
                {"company": "Acme, Inc.", "location": "Istanbul, Türkiye", "job_title": "Lead"}
            ],
            "certifications": [
                {"name": "Certified, Advanced", "issuer": "Org, Inc.", "date": "2021-03"}
            ],
        }
    )

    document = parse(render(cv))

    assert document.of("h3") == [
        "University of California, Berkeley | Berkeley, California, USA",
        "Acme, Inc. | Istanbul, Türkiye",
    ]
    assert "Certified, Advanced | Org, Inc. | Mar 2021" in document.of("li")


def test_the_technologies_of_a_project_carry_a_label() -> None:
    cv = CV.model_validate(
        {
            "projects": [
                {"name": "Tool", "technologies": ["Python", "pytest"], "description": "A tool."}
            ]
        }
    )

    assert "<em>Technologies: Python, pytest</em>" in render(cv)
    assert "<em>Teknolojiler: Python, pytest</em>" in render(cv, language="tr")


def test_a_list_with_a_comma_in_an_item_uses_semicolons() -> None:
    cv = CV.model_validate(
        {
            "skills": {
                "technical_skills": ["Excel (pivot tables, VLOOKUP)", "Python"],
                "soft_skills": ["Teamwork", "Mentoring"],
            },
            "projects": [{"name": "Tool", "technologies": ["C, C++", "Rust"]}],
        }
    )

    items = parse(render(cv)).of("li")

    assert "Technical skills: Excel (pivot tables, VLOOKUP); Python" in items
    assert "Soft skills: Teamwork, Mentoring" in items
    assert "<em>Technologies: C, C++; Rust</em>" in render(cv)


def test_a_short_contact_item_is_never_broken_over_two_lines_but_a_huge_one_may() -> None:
    short = "https://github.com/" + "a" * 40
    huge = "https://example.com/" + "b" * 120
    cv = CV.model_validate(
        {"contact": {"full_name": "Ada", "github_url": short, "website_url": huge}}
    )

    html = render(cv)

    assert f'<span class="nowrap"><a href="{short}">{short}</a></span>' in html
    assert (
        f'<span class="nowrap"><a href="{huge}">' not in html
    )  # it would run off the page: it may wrap


def test_the_contact_items_are_separated_outside_the_unbreakable_parts() -> None:
    cv = CV.model_validate(
        {"contact": {"full_name": "Ada", "email": "ada@example.com", "location": "Ankara, Türkiye"}}
    )

    email = '<span class="nowrap"><a href="mailto:ada@example.com">ada@example.com</a></span>'
    place = '<span class="nowrap">Ankara, Türkiye</span>'
    assert f"{email} | {place}" in render(cv)
