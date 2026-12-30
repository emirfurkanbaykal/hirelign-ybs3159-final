"""The ATS round trip: the PDF the application makes can be read back, with nothing lost.

    Input JSON -> Jinja2 HTML -> WeasyPrint PDF (in memory) -> PdfPlumberExtractor (S1-1) -> text
               -> CV parser (S1-3) -> Output JSON, which must equal the input.

The PDF and its text are real. The one stand-in is the language model inside the S1-3 parser: a
reference reader (``ats_reader.py``) reads the extracted text and nothing else, so a template that
drops, hides, reorders or blurs a field makes it fail. ``tests/live/test_ats_roundtrip_live.py``
runs the same flow with the real model.

This file is part of the normal ``pytest`` run and is the check for every change to the template or
the style sheet. It needs the PDF engine; set ``REQUIRE_PDF_ENGINE=1`` in CI so that a missing
engine fails the run instead of skipping this proof.
"""

import asyncio
import builtins
import functools
import glob
import io
import re
import tempfile
from pathlib import Path
from typing import Any

import pytest

from app.schemas.cv import CV
from app.schemas.cv_extraction import CVExtraction
from app.services.cv.prompts import CV_EXTRACTION_SYSTEM_PROMPT
from app.services.pdf import build_pdf_extractor
from app.services.rendering import HarvardHtmlRenderer
from app.services.rendering.harvard import TEMPLATE_DIR, TEMPLATE_NAME
from tests.integration.corpus import CASES, EXAMPLES
from tests.integration.roundtrip import (
    HEADINGS,
    SETTINGS,
    RoundTrip,
    audit,
    diff_cv,
    problems_of,
    reading_order_problems,
    round_trip,
)
from tests.pdf_engine import real_engine

IDS = [case.id for case in CASES]


@functools.cache
def trip(case_id: str) -> RoundTrip:
    """The round trip of one case (made once: the PDF and the parse are deterministic)."""
    case = EXAMPLES[case_id]
    return asyncio.run(round_trip(case.data, case.language))


def flat(text: str) -> str:
    return " ".join(text.split())


# === the flow, on a real PDF ========================================================


def test_the_input_json_goes_all_the_way_through_and_comes_back() -> None:
    source = CV.model_validate(EXAMPLES["mock-en"].data).model_dump_json()

    result = asyncio.run(round_trip(source, "en"))

    assert result.cv_in == CV.model_validate_json(source)
    assert result.cv_out.model_dump(mode="json", exclude_none=True) == result.cv_in.model_dump(
        mode="json", exclude_none=True
    )


def test_the_text_comes_from_a_real_pdf_binary() -> None:
    result = trip("mock-en")

    assert isinstance(result.pdf, bytes) and result.pdf.startswith(b"%PDF-")
    assert result.document.page_count >= 2 and result.document.has_text_layer
    again = asyncio.run(build_pdf_extractor(SETTINGS).extract(result.pdf))
    assert again.full_text == result.text  # the text is a function of the PDF bytes, nothing else


def test_the_real_cv_parser_is_in_the_loop_and_receives_exactly_the_extracted_text() -> None:
    result = trip("mock-en")

    [(operation, system, user, schema)] = result.llm.calls
    assert operation == "generate_structured" and schema is CVExtraction
    assert system == CV_EXTRACTION_SYSTEM_PROMPT
    assert result.text in user  # the S1-3 message holds the PDF's text, whole


def test_a_text_that_does_not_come_from_the_pdf_cannot_pass() -> None:
    """The reader sees only the text: another text gives another CV."""
    other = asyncio.run(round_trip(EXAMPLES["turkish-mock"].data, "tr"))

    assert diff_cv(trip("mock-en").cv_in, other.cv_out)


# === AC1: chronological and logical reading order ===================================


@pytest.mark.parametrize("case_id", IDS)
def test_the_extracted_text_keeps_the_logical_reading_order(case_id: str) -> None:
    result = trip(case_id)

    assert reading_order_problems(result.text, result.cv_in, result.language) == []
    assert result.document.warnings == []  # no column, no unclear layout


def test_the_sections_come_in_harvard_order_each_one_once() -> None:
    for language in ("en", "tr"):
        result = trip("mock-en" if language == "en" else "mock-with-turkish-headings")
        names = HEADINGS[language]
        lines = [line.strip() for line in result.text.splitlines()]

        positions = [
            lines.index(names[key])
            for key in (
                "summary",
                "education",
                "experience",
                "projects",
                "skills",
                "certifications",
                "languages",
            )
        ]

        assert positions == sorted(positions)
        assert all(lines.count(names[key]) == 1 for key in names)


def test_the_name_and_the_contact_line_come_first() -> None:
    lines = trip("mock-en").text.splitlines()

    assert lines[0] == "Ayşe Yılmaz" and "ayse.yilmaz@example.com" in lines[1]


def test_the_positions_come_out_in_the_order_of_the_cv_whatever_that_order_is() -> None:
    data = EXAMPLES["mock-en"].data
    positions = data["work_experience"]
    companies = [position["company"] for position in positions]

    for ordering in (positions, list(reversed(positions))):
        result = asyncio.run(round_trip(data | {"work_experience": ordering}, "en"))
        flat_text = flat(result.text)
        found = [flat_text.index(position["company"]) for position in ordering]

        assert found == sorted(found)
        assert [p.company for p in result.cv_out.work_experience] == [
            p["company"] for p in ordering
        ]
    assert companies  # the CV does have positions to order


def test_a_cv_that_runs_over_many_pages_reads_in_order_without_a_gap() -> None:
    result = trip("long-14-positions-en")

    assert result.document.page_count >= 4
    markers = re.findall(r"END(\d\d)X(\d)", result.text)
    assert markers == [(f"{n:02d}", str(b)) for n in range(1, 15) for b in range(1, 6)]
    assert len(result.cv_out.work_experience) == 14


# === AC2: the parsed CV equals the input ============================================


@pytest.mark.parametrize("case_id", IDS)
def test_the_parsed_cv_matches_the_input_cv(case_id: str) -> None:
    result = trip(case_id)

    assert diff_cv(result.cv_in, result.cv_out) == []


@pytest.mark.parametrize(
    "case_id",
    ["mock-en", "turkish-mock", "mock-with-turkish-headings", "turkish-mock-with-english-headings"],
)
def test_the_mock_cvs_come_back_identical_not_just_similar(case_id: str) -> None:
    result = trip(case_id)

    assert result.cv_out.model_dump(mode="json", exclude_none=True) == result.cv_in.model_dump(
        mode="json", exclude_none=True
    )


@pytest.mark.parametrize("case_id", IDS)
def test_no_skill_job_title_date_or_bullet_point_is_lost(case_id: str) -> None:
    before, after = trip(case_id).cv_in, trip(case_id).cv_out
    text = flat(trip(case_id).text)

    for skill in [*before.skills.technical_skills, *before.skills.soft_skills]:
        assert flat(skill) in text, f"skill {skill!r} is not in the PDF text"
    assert after.skills == before.skills
    assert [w.job_title for w in after.work_experience] == [
        w.job_title for w in before.work_experience
    ]
    assert [(w.start_date, w.end_date) for w in after.work_experience] == [
        (w.start_date, w.end_date) for w in before.work_experience
    ]
    assert [w.bullet_points for w in after.work_experience] == [
        w.bullet_points for w in before.work_experience
    ]
    assert [(e.start_date, e.end_date) for e in after.education] == [
        (e.start_date, e.end_date) for e in before.education
    ]
    assert [p.bullet_points for p in after.projects] == [p.bullet_points for p in before.projects]


def test_the_dates_in_every_shape_survive_unchanged() -> None:
    result = trip("edge:every-date-shape")

    got = [(w.company, w.start_date, w.end_date) for w in result.cv_out.work_experience]
    assert got == [
        ("StartOnly", "2018-06", None),
        ("EndOnly", None, "2019-12"),
        ("SameYear", "2020", "2020"),
        ("FreeForm", "Spring 2017", "2017-09"),
    ]
    assert [(e.start_date, e.end_date) for e in result.cv_out.education] == [
        (None, "2016"),
        ("2015-02", None),
    ]


def test_a_name_and_its_place_are_never_taken_for_each_other() -> None:
    result = trip("edge:commas-in-names")

    assert result.cv_out.work_experience[0].company == "Acme, Inc."
    assert result.cv_out.work_experience[0].location == "Istanbul, Türkiye"
    assert result.cv_out.education[0].institution == "University of California, Berkeley"
    assert result.cv_out.education[0].location == "Berkeley, California, USA"


def test_the_contact_details_are_not_cut_in_two_by_the_page() -> None:
    result = trip("mock-en")

    assert result.cv_out.contact == result.cv_in.contact
    lines = result.text.splitlines()
    assert any("https://github.com/ayse-example" in line for line in lines)  # on one physical line
    assert any("linkedin.com/in/ayse-yilmaz-example" in line for line in lines)


def test_a_contact_item_too_long_for_a_line_may_wrap_but_loses_not_one_character() -> None:
    url = "https://example.com/" + "a-very-long-path-segment/" * 6 + "end"
    data = {
        "contact": {"full_name": "Long Item", "email": "long@example.com", "website_url": url},
        "skills": {"technical_skills": ["Python", "SQL", "Git", "Docker"]},
        "summary": "A developer with a very long address on the contact line of the CV.",
    }

    text = trip_of(data)

    assert url in "".join(text.split())


def trip_of(data: dict[str, Any]) -> str:
    return asyncio.run(round_trip(data, "en")).text


def test_special_characters_ligatures_and_symbols_come_back_exactly() -> None:
    result = trip("edge:special-characters")

    assert result.cv_out.summary == result.cv_in.summary
    assert (
        result.cv_out.work_experience[0].bullet_points
        == result.cv_in.work_experience[0].bullet_points
    )
    assert (
        "fi" in flat(result.text) and "\ufb01" not in result.text
    )  # no ligature glyph in the text layer


# === AC3: the guard works: a broken template or style sheet fails the round trip ====


def broken_renderer(
    tmp_path: Path, *, css: str = "", html: tuple[str, str] | None = None
) -> HarvardHtmlRenderer:
    """The Harvard renderer with a deliberate fault added to a copy of the template."""
    directory = tmp_path / "templates"
    directory.mkdir(parents=True)
    for source in TEMPLATE_DIR.iterdir():
        (directory / source.name).write_text(source.read_text("utf-8"), "utf-8")
    if css:
        (directory / "style.css").write_text(
            (directory / "style.css").read_text("utf-8") + "\n" + css, "utf-8"
        )
    if html:
        template = (directory / TEMPLATE_NAME).read_text("utf-8")
        assert html[0] in template, "the sabotage does not apply to the template any more"
        (directory / TEMPLATE_NAME).write_text(template.replace(*html, 1), "utf-8")
    return HarvardHtmlRenderer(directory)


def test_the_guard_passes_an_unharmed_copy_of_the_template(tmp_path: Path) -> None:
    for case_id in ("mock-en", "turkish-mock", "edge:commas-in-names"):
        case = EXAMPLES[case_id]

        assert (
            audit(
                case.data,
                case.language,
                html_renderer=broken_renderer(tmp_path / case_id.replace(":", "_")),
            )
            == []
        )


CSS_FAULTS = {
    "bullets hidden": "li { display: none; }",
    "last bullet of every list invisible": "li:last-child { visibility: hidden; }",
    "two columns": "main { column-count: 2; }",
    "bottom to top by flex, same DOM order": (
        "main { display: flex; flex-direction: column-reverse; }"
    ),
    "contact line moved off the page": ".contact { position: absolute; left: -3000pt; }",
    "letter-spaced headings": "h2 { letter-spacing: 1em; }",
    "positions hidden": "article.entry { display: none; }",
    "entry text floated to the right": "article.entry p { float: right; width: 45%; }",
}


@pytest.mark.parametrize("fault", list(CSS_FAULTS))
def test_a_css_fault_that_hides_or_scrambles_content_fails_the_round_trip(
    fault: str, tmp_path: Path
) -> None:
    case = EXAMPLES["mock-en"]

    problems = audit(
        case.data, case.language, html_renderer=broken_renderer(tmp_path, css=CSS_FAULTS[fault])
    )

    assert problems, f"the round trip did not notice: {fault}"


HTML_FAULTS = {
    "skills, certificates and languages not rendered": (
        "{% for line in section.lines %}",
        "{% for line in section.lines[:0] %}",
    ),
    "only the first bullet point of an entry": (
        "{% for bullet in entry.bullets %}",
        "{% for bullet in entry.bullets[:1] %}",
    ),
    "summary left out": ("{% if cv.summary or cv.summary_points %}", "{% if false %}"),
    "name left out": ("<h1>{{ cv.title }}</h1>", "<h1></h1>"),
    "job titles left out": ("<em>{{ entry.subtitle }}</em>", ""),
}


@pytest.mark.parametrize("fault", list(HTML_FAULTS))
def test_a_template_fault_that_drops_content_fails_the_round_trip(
    fault: str, tmp_path: Path
) -> None:
    case = EXAMPLES["mock-en"]

    problems = audit(
        case.data, case.language, html_renderer=broken_renderer(tmp_path, html=HTML_FAULTS[fault])
    )

    assert problems, f"the round trip did not notice: {fault}"


def test_a_lost_skill_is_named_in_the_failure(tmp_path: Path) -> None:
    case = EXAMPLES["mock-en"]
    renderer = broken_renderer(
        tmp_path, html=HTML_FAULTS["skills, certificates and languages not rendered"]
    )

    problems = audit(case.data, case.language, html_renderer=renderer)

    assert any("skills" in problem or "Python" in problem for problem in problems)


def test_the_failure_says_what_was_lost_and_where(tmp_path: Path) -> None:
    case = EXAMPLES["mock-en"]
    renderer = broken_renderer(
        tmp_path, html=HTML_FAULTS["only the first bullet point of an entry"]
    )

    problems = audit(case.data, case.language, html_renderer=renderer)

    assert any(
        problem.startswith("cv.work_experience[0].bullet_points[1]: lost") for problem in problems
    )


# === independence: everything in memory =============================================


def test_the_whole_round_trip_happens_in_memory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    real_engine()
    asyncio.run(
        round_trip(EXAMPLES["mock-en"].data, "en")
    )  # warm-up: the engine opens its own libraries once
    writes: list[str] = []
    real_open, real_io_open = builtins.open, io.open

    def watching(opener: Any) -> Any:
        def inner(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
            if any(flag in str(mode) for flag in "wax+"):
                writes.append(str(file))
            return opener(file, mode, *args, **kwargs)

        return inner

    created: list[str] = []

    def noting(name: str, original: Any) -> Any:
        def inner(*args: Any, **kwargs: Any) -> Any:
            created.append(name)
            return original(*args, **kwargs)

        return inner

    monkeypatch.setattr(builtins, "open", watching(real_open))
    monkeypatch.setattr(io, "open", watching(real_io_open))
    for name in (
        "mkstemp",
        "mkdtemp",
        "NamedTemporaryFile",
        "TemporaryFile",
        "SpooledTemporaryFile",
        "TemporaryDirectory",
    ):
        monkeypatch.setattr(tempfile, name, noting(name, getattr(tempfile, name)))
    monkeypatch.chdir(tmp_path)
    before = set(glob.glob(f"{tempfile.gettempdir()}/*.pdf"))

    result = asyncio.run(round_trip(EXAMPLES["turkish-mock"].data, "tr"))

    assert problems_of(result) == []
    assert writes == [] and created == [] and list(tmp_path.iterdir()) == []
    assert set(glob.glob(f"{tempfile.gettempdir()}/*.pdf")) == before
    with open(
        tmp_path / "canary", "w"
    ) as handle:  # the watcher does see writes: this test can fail
        handle.write("x")
    assert writes == [str(tmp_path / "canary")]


def test_the_stages_pass_bytes_not_file_names() -> None:
    result = trip("mock-en")

    assert isinstance(result.pdf, bytes) and isinstance(result.document.full_text, str)
    assert not any(isinstance(value, Path) for value in vars(result).values())


# === a core requirement of the test run =============================================


def test_this_round_trip_is_part_of_the_normal_test_run() -> None:
    marks = [mark.name for mark in getattr(__import__(__name__, fromlist=["x"]), "pytestmark", [])]

    assert Path(__file__).as_posix().endswith("tests/integration/test_ats_roundtrip.py")
    assert "live" not in marks and "skip" not in marks and "slow" not in marks
    assert len(CASES) >= 40  # the golden set (twice), the mock CVs and the hard shapes


def test_the_corpus_covers_both_languages_and_every_golden_cv() -> None:
    assert {case.language for case in CASES} == {"en", "tr"}
    assert sum(1 for case in CASES if case.id.startswith("golden:")) == 30
