"""Interface for turning PDF bytes into text (core domain).

Business code depends on :class:`PdfTextExtractor` only; the concrete library
(pdfplumber) is imported solely inside the adapter module in ``app.services.pdf``.
"""

from typing import Protocol, runtime_checkable

from app.schemas.document import ExtractedDocument


@runtime_checkable
class PdfTextExtractor(Protocol):
    """Reads a PDF held in memory and returns its text in natural reading order."""

    async def extract(self, data: bytes) -> ExtractedDocument:
        """Extract text, links and warnings from ``data``.

        Nothing is written to disk and nothing is logged by implementations.

        Raises:
            PdfUnsupportedTypeError: ``data`` is not a PDF.
            PdfTooLargeError: The file exceeds the size limit.
            PdfTooManyPagesError: The document exceeds the page limit.
            PdfEncryptedError: The PDF is encrypted or password-protected.
            PdfCorruptError: The PDF is damaged and cannot be read.
            PdfScannedError: The PDF has no selectable text (scanned or image-only).
        """
        ...
