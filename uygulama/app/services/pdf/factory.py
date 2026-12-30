"""Builds the configured :class:`PdfTextExtractor` from application settings.

The pdfplumber adapter is imported lazily, so code that only uses the interface
(or this factory) does not load the PDF libraries until an extractor is created.
"""

from app.core.config import Settings
from app.core.pdf import PdfTextExtractor
from app.services.pdf.validator import PdfValidator


def build_pdf_extractor(settings: Settings) -> PdfTextExtractor:
    """Create the PDF text extractor with the limits from ``settings``."""
    from app.services.pdf.pdfplumber_extractor import PdfPlumberExtractor

    validator = PdfValidator(
        max_size_bytes=int(settings.max_pdf_size_mb * 1024 * 1024),
        max_pages=settings.max_pdf_pages,
    )
    return PdfPlumberExtractor(validator, min_chars_per_page=settings.min_chars_per_page)
