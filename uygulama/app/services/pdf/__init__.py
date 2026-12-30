"""PDF reading services. Use :func:`build_pdf_extractor` to get the configured extractor."""

from app.services.pdf.factory import build_pdf_extractor
from app.services.pdf.validator import PdfValidator

__all__ = ["PdfValidator", "build_pdf_extractor"]
