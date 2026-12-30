"""The PDF inspector tells a text document from a picture, embedded fonts from named ones."""

import io
from collections.abc import Callable

import pytest
from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app.schemas.cv import CV
from app.services.pdf.inspector import inspect_pdf
from app.services.rendering import HarvardHtmlRenderer
from scripts.render_cv import SAMPLE_CV
from tests.pdf_engine import real_engine


def make(draw: Callable[[canvas.Canvas], None], pages: int = 1) -> bytes:
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=(595.28, 841.89))
    for _ in range(pages):
        draw(page)
        page.showPage()
    page.save()
    return buffer.getvalue()


def text_page(page: canvas.Canvas) -> None:
    page.setFont("Helvetica", 12)
    page.drawString(72, 700, "Plain text on a page")


def test_a_text_pdf_with_a_named_font_is_reported_as_not_embedded() -> None:
    report = inspect_pdf(make(text_page))

    assert report.pages == 1 and report.chars == len("Plain text on a page")
    assert [(font.name, font.embedded) for font in report.fonts] == [("Helvetica", False)]
    assert not report.all_fonts_embedded and report.text == "Plain text on a page"


def test_a_pdf_without_any_text_has_no_font_and_is_not_called_embedded() -> None:
    report = inspect_pdf(make(lambda page: page.rect(10, 10, 50, 50)))

    assert report.fonts == () and report.chars == 0 and not report.all_fonts_embedded


def test_a_picture_in_the_pdf_is_counted() -> None:
    def picture_page(page: canvas.Canvas) -> None:
        page.drawImage(ImageReader(Image.new("RGB", (40, 40), "red")), 72, 600, 100, 100)

    assert inspect_pdf(make(picture_page)).images == 1


def test_pages_and_their_texts_are_listed_in_order() -> None:
    counter = iter(range(1, 4))

    def numbered(page: canvas.Canvas) -> None:
        page.drawString(72, 700, f"Page number {next(counter)}")

    report = inspect_pdf(make(numbered, pages=3))

    assert report.pages == 3 and report.page_texts == (
        "Page number 1",
        "Page number 2",
        "Page number 3",
    )
    assert report.page_size == pytest.approx((595.28, 841.89))


def test_an_untagged_pdf_has_no_structure_and_no_language() -> None:
    report = inspect_pdf(make(text_page))

    assert not report.tagged and report.roles == {} and report.language is None


def test_a_pdf_from_the_engine_is_embedded_and_tagged() -> None:
    html = HarvardHtmlRenderer().render_html(CV.model_validate(SAMPLE_CV))

    report = inspect_pdf(real_engine().html_to_pdf(html))

    assert report.all_fonts_embedded and report.tagged and report.images == 0
    assert report.roles["H1"] == 1 and report.language == "en"
