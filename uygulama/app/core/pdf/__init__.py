"""PDF domain contract: interface and errors. No PDF library code here."""

from app.core.pdf.base import PdfTextExtractor
from app.core.pdf.errors import (
    PdfCorruptError,
    PdfEncryptedError,
    PdfError,
    PdfScannedError,
    PdfTooLargeError,
    PdfTooManyPagesError,
    PdfUnsupportedTypeError,
)

__all__ = [
    "PdfCorruptError",
    "PdfEncryptedError",
    "PdfError",
    "PdfScannedError",
    "PdfTextExtractor",
    "PdfTooLargeError",
    "PdfTooManyPagesError",
    "PdfUnsupportedTypeError",
]
