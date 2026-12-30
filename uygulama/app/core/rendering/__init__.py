"""Rendering domain contract: interfaces and errors. No template or PDF engine code here."""

from app.core.rendering.base import CVPdfRenderer, CVRenderer, HtmlToPdfConverter
from app.core.rendering.errors import PdfEngineUnavailableError, RenderingError

__all__ = [
    "CVPdfRenderer",
    "CVRenderer",
    "HtmlToPdfConverter",
    "PdfEngineUnavailableError",
    "RenderingError",
]
