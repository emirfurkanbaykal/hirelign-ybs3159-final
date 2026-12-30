"""Builds synthetic PDFs for tests (no real CV is ever stored in the repository).

Uses ``reportlab`` with its bundled Bitstream Vera font, which contains all Turkish
letters, so the generated files are identical on every machine.
"""

import io
import os
from collections.abc import Sequence

import reportlab
from PIL import Image
from reportlab.lib import pdfencrypt
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

FONT = "Vera"
FONT_SIZE = 9
PAGE_WIDTH, PAGE_HEIGHT = A4
TOP = PAGE_HEIGHT - 60
LINE_HEIGHT = 14

_fonts_dir = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
pdfmetrics.registerFont(TTFont(FONT, os.path.join(_fonts_dir, "Vera.ttf")))


def body_lines(prefix: str, count: int) -> list[str]:
    """Filler lines such as ``L01 alpha beta gamma delta``: unique, easy to locate."""
    return [f"{prefix}{index:02d} alpha beta gamma delta" for index in range(1, count + 1)]


def _new_canvas(encrypt: object = None) -> tuple[Canvas, io.BytesIO]:
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=A4, encrypt=encrypt)
    canvas.setFont(FONT, FONT_SIZE)
    return canvas, buffer


def _draw_lines(canvas: Canvas, lines: Sequence[str], x: float, top: float) -> None:
    canvas.setFont(FONT, FONT_SIZE)
    for index, line in enumerate(lines):
        canvas.drawString(x, top - index * LINE_HEIGHT, line)


def text_pdf(pages: Sequence[Sequence[str]], *, encrypt: object = None) -> bytes:
    """One column of text per page, starting at the left margin. ``[]`` makes a blank page."""
    canvas, buffer = _new_canvas(encrypt)
    for lines in pages:
        _draw_lines(canvas, lines, 72, TOP)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def two_column_pdf(
    left: Sequence[str],
    right: Sequence[str],
    *,
    header: Sequence[str] = (),
    left_x: float = 72,
    right_x: float = 320,
    right_offset: float = 0,
) -> bytes:
    """A page with an optional full-width header and two columns side by side.

    Left and right lines share the same vertical positions (shifted by
    ``right_offset``), so a naive line-by-line reader would interleave them.
    """
    canvas, buffer = _new_canvas()
    _draw_lines(canvas, header, 72, TOP)
    body_top = TOP - len(header) * LINE_HEIGHT - (LINE_HEIGHT if header else 0)
    _draw_lines(canvas, left, left_x, body_top)
    _draw_lines(canvas, right, right_x, body_top + right_offset)
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def link_pdf(links: Sequence[tuple[str, str]]) -> bytes:
    """A text page where each ``(label, url)`` pair is a clickable link annotation."""
    canvas, buffer = _new_canvas()
    for index, (label, url) in enumerate(links):
        y = TOP - index * LINE_HEIGHT * 2
        canvas.drawString(72, y, label)
        width = canvas.stringWidth(label, FONT, FONT_SIZE)
        canvas.linkURL(url, (72, y - 2, 72 + width, y + FONT_SIZE), relative=0)
    _draw_lines(canvas, body_lines("K", 10), 72, 300)
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def image_only_pdf(pages: int = 1) -> bytes:
    """Pages that contain only a picture (like a scan): no text layer at all."""
    canvas, buffer = _new_canvas()
    picture = Image.new("RGB", (200, 120), color=(230, 230, 230))
    for _ in range(pages):
        canvas.drawImage(ImageReader(picture), 72, 500, width=400, height=240)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def encrypted_pdf(*, user_password: str, owner_password: str = "owner-secret") -> bytes:
    """A PDF protected by a password (``user_password=""`` means owner password only)."""
    encryption = pdfencrypt.StandardEncryption(
        userPassword=user_password, ownerPassword=owner_password, strength=128
    )
    return text_pdf([body_lines("E", 12)], encrypt=encryption)


def corrupt_pdf() -> bytes:
    """Has a valid PDF header but garbage as content."""
    return b"%PDF-1.4\n" + bytes(range(256)) * 3


def truncated_pdf(data: bytes) -> bytes:
    """A valid PDF cut in half."""
    return data[: len(data) // 2]


def realistic_cv_pdf(
    header: Sequence[str],
    sidebar: Sequence[tuple[str, Sequence[str]]],
    main: Sequence[tuple[str, Sequence[str]]],
) -> bytes:
    """A CV laid out like a real two-column resume, built with flowing paragraphs.

    A full-width header sits on top; below it a narrow sidebar and a wide main column
    hold ``(heading, bullet paragraphs)`` sections. Paragraphs wrap over several lines
    and headings use a larger font, so line positions are irregular, unlike the
    simple grid of :func:`two_column_pdf`.
    """
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import BaseDocTemplate, Frame, FrameBreak, PageTemplate, Paragraph

    buffer = io.BytesIO()
    document = BaseDocTemplate(buffer, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36)
    width = PAGE_WIDTH - 72
    header_frame = Frame(36, PAGE_HEIGHT - 120, width, 84, id="header", showBoundary=0)
    sidebar_frame = Frame(36, 36, 150, PAGE_HEIGHT - 170, id="sidebar", showBoundary=0)
    main_frame = Frame(206, 36, width - 170, PAGE_HEIGHT - 170, id="main", showBoundary=0)
    document.addPageTemplates([PageTemplate(frames=[header_frame, sidebar_frame, main_frame])])

    title = ParagraphStyle("title", fontName=FONT, fontSize=20, leading=24)
    contact = ParagraphStyle("contact", fontName=FONT, fontSize=9, leading=12)
    heading = ParagraphStyle("heading", fontName=FONT, fontSize=12, leading=16, spaceBefore=8)
    body = ParagraphStyle(
        "body", fontName=FONT, fontSize=9, leading=12, leftIndent=10, bulletFontName=FONT
    )

    story: list[object] = [Paragraph(header[0], title)]
    story += [Paragraph(line, contact) for line in header[1:]]
    story.append(FrameBreak())
    for section_title, items in sidebar:
        story.append(Paragraph(section_title, heading))
        story += [Paragraph(item, body, bulletText="•") for item in items]
    story.append(FrameBreak())
    for section_title, items in main:
        story.append(Paragraph(section_title, heading))
        story += [Paragraph(item, body, bulletText="•") for item in items]
    document.build(story)
    return buffer.getvalue()


def text_pdf_with_photo(lines: Sequence[str], *, megabytes: float) -> bytes:
    """A page of text and a photo of noise (it does not compress): a CV with a big picture.

    A real CV with a portrait is a few MB, which is more than the 1 MiB that Starlette keeps in
    memory before it writes an uploaded file to a temporary file on disk.
    """
    side = int((megabytes * 1024 * 1024 / 3) ** 0.5)
    photo = Image.frombytes("RGB", (side, side), os.urandom(side * side * 3))
    canvas, buffer = _new_canvas()
    _draw_lines(canvas, lines, 72, TOP)
    canvas.drawImage(ImageReader(photo), 72, 72, width=120, height=120)
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()
