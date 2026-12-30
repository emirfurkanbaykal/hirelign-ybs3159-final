"""Interfaces of CV rendering: a CV in, an ATS-friendly document out (HTML, then PDF)."""

import io
from typing import Protocol, runtime_checkable

from app.core.phrasing import Language
from app.schemas.cv import CV


@runtime_checkable
class CVRenderer(Protocol):
    """Renders a CV as an HTML document."""

    def render_html(
        self, cv: CV, *, language: Language = "en", include_references: bool = True
    ) -> str:
        """The CV as one self-contained HTML document (single column, serif, no graphics).

        ``language`` chooses the headings (``Education`` or ``Eğitim``) and the month names; the
        content is the CV's own. Nothing in the CV is changed, reordered or left out, except that
        ``include_references=False`` leaves the references section out (S7-4).

        Raises:
            RenderingError: The template or the style sheet is broken.
        """
        ...


@runtime_checkable
class HtmlToPdfConverter(Protocol):
    """Turns an HTML document into a PDF, in memory."""

    async def convert(self, html: str) -> io.BytesIO:
        """The PDF of ``html``: vector text (selectable, copyable), fonts embedded.

        The result lives only in memory (a stream at position 0, ready for a streaming
        response); nothing is written to disk.

        Raises:
            PdfEngineUnavailableError: The PDF engine cannot be loaded.
            RenderingError: The document is empty or too large, or the engine failed.
        """
        ...


@runtime_checkable
class CVPdfRenderer(Protocol):
    """Renders a CV as a PDF, in memory."""

    async def render_pdf(
        self, cv: CV, *, language: Language = "en", include_references: bool = True
    ) -> io.BytesIO:
        """The CV as a PDF stream (the Harvard HTML, converted).

        Raises:
            PdfEngineUnavailableError: The PDF engine cannot be loaded.
            RenderingError: The template or the engine failed.
        """
        ...
