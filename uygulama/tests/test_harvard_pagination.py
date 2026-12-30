"""The print rules, checked with a real print engine (WeasyPrint) when it is installed.

The rest of the suite checks the CSS rules as text. These tests turn the document into an A4 PDF and
look at the result: page size, margins, no entry split across pages, and a PDF text layer in the
same order as the document. They are skipped where WeasyPrint cannot load its native libraries.
"""

import copy
import io
from typing import Any

import pdfplumber

from app.schemas.cv import CV
from app.services.rendering import build_harvard_renderer
from scripts.render_cv import SAMPLE_CV
from tests.pdf_engine import real_engine

MM = 72 / 25.4
ENTRIES = 12


def pdf_pages(data: dict[str, Any]) -> list[Any]:
    html = build_harvard_renderer().render_html(CV.model_validate(data))
    pdf_bytes = real_engine().html_to_pdf(html)
    return list(pdfplumber.open(io.BytesIO(pdf_bytes)).pages)


def stress_cv() -> dict[str, Any]:
    data = copy.deepcopy(SAMPLE_CV)
    data["work_experience"] = [
        {
            "company": f"Company {n:02d}",
            "job_title": f"Role {n:02d}",
            "start_date": "2010-01",
            "end_date": "2012-01",
            "bullet_points": [
                f"Entry {n:02d} bullet {b} " + "does some work and reports on it " * 3
                for b in range(1, 6)
            ],
        }
        for n in range(1, ENTRIES + 1)
    ]
    return data


def test_the_page_is_a4() -> None:
    page = pdf_pages(SAMPLE_CV)[0]

    assert (round(page.width), round(page.height)) == (595, 842)


def test_the_text_stays_inside_the_margins() -> None:
    for page in pdf_pages(stress_cv()):
        words = page.extract_words()
        assert min(word["x0"] for word in words) >= 15 * MM - 2
        assert max(word["x1"] for word in words) <= 595 - 15 * MM + 2
        assert min(word["top"] for word in words) >= 16 * MM - 2
        assert max(word["bottom"] for word in words) <= 842 - 16 * MM + 2


def test_a_long_cv_flows_onto_more_pages() -> None:
    assert len(pdf_pages(stress_cv())) >= 4


def test_no_experience_block_is_split_across_pages() -> None:
    texts = [page.extract_text() or "" for page in pdf_pages(stress_cv())]

    for n in range(1, ENTRIES + 1):
        first = next(i for i, text in enumerate(texts) if f"Company {n:02d}" in text)
        last = next(i for i, text in enumerate(texts) if f"Entry {n:02d} bullet 5" in text)
        assert first == last, f"entry {n} runs from page {first + 1} to page {last + 1}"


def test_a_heading_is_never_the_last_line_of_a_page() -> None:
    for page in pdf_pages(stress_cv())[:-1]:
        lines = (page.extract_text() or "").strip().splitlines()
        assert not lines[-1].startswith("Company ") and lines[-1].upper() != lines[-1]


def test_the_text_layer_follows_the_order_of_the_document() -> None:
    text = "\n".join(page.extract_text() or "" for page in pdf_pages(SAMPLE_CV))
    order = [
        "Ayşe Yılmaz", "SUMMARY", "EDUCATION", "PROFESSIONAL EXPERIENCE", "Globex Ltd", "Acme Corp",
        "Initech", "PROJECTS", "SKILLS", "CERTIFICATIONS", "LANGUAGES",
    ]  # fmt: skip

    positions = [text.index(item) for item in order]

    assert positions == sorted(positions)


def test_the_pdf_has_no_images() -> None:
    assert all(not page.images for page in pdf_pages(SAMPLE_CV))
