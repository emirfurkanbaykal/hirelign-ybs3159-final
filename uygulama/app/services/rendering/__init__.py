"""CV rendering: HTML (``HarvardHtmlRenderer``) and PDF (``build_pdf_renderer``)."""

from app.core.config import Settings
from app.core.rendering import CVPdfRenderer
from app.services.rendering.harvard import HarvardHtmlRenderer
from app.services.rendering.pdf import PdfResumeRenderer, WeasyPrintConverter


def build_harvard_renderer() -> HarvardHtmlRenderer:
    """The Harvard renderer with the template that ships in ``app/templates``."""
    return HarvardHtmlRenderer()


def build_pdf_renderer(settings: Settings) -> CVPdfRenderer:
    """CV to PDF, in memory: the Harvard HTML, converted by WeasyPrint.

    Build it **once** and share it (it owns the limit on simultaneous PDFs,
    ``PDF_MAX_CONCURRENT_RENDERS``). WeasyPrint is loaded on first use.
    """
    converter = WeasyPrintConverter(max_concurrent=settings.pdf_max_concurrent_renders)
    return PdfResumeRenderer(build_harvard_renderer(), converter)


__all__ = [
    "HarvardHtmlRenderer",
    "PdfResumeRenderer",
    "WeasyPrintConverter",
    "build_harvard_renderer",
    "build_pdf_renderer",
]
