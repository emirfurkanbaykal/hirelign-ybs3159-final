"""Domain errors for reading PDF files.

They extend :class:`app.core.exceptions.ParsingError` (and so the S0-3 base
exception), which means the global handlers already turn them into the standard
JSON error response. Messages are safe to show to the user: they describe the
problem and the configured limits, never document content.
"""

from app.core.exceptions import ParsingError


class PdfError(ParsingError):
    """Base class for every PDF reading error."""

    code = "pdf_error"
    http_status = 422


class PdfUnsupportedTypeError(PdfError):
    """The uploaded content is not a PDF (checked by content, not by file extension)."""

    code = "pdf_unsupported_type"
    http_status = 415


class PdfTooLargeError(PdfError):
    """The file is larger than the configured size limit."""

    code = "pdf_too_large"
    http_status = 413


class PdfTooManyPagesError(PdfError):
    """The document has more pages than the configured limit."""

    code = "pdf_too_many_pages"
    http_status = 413


class PdfEncryptedError(PdfError):
    """The PDF is encrypted or password-protected. No password is ever guessed or bypassed."""

    code = "pdf_encrypted"
    http_status = 422


class PdfCorruptError(PdfError):
    """The PDF is damaged or malformed and cannot be read."""

    code = "pdf_corrupt"
    http_status = 422


class PdfScannedError(PdfError):
    """The PDF has (almost) no selectable text: it is scanned, image-only or unreadable."""

    code = "pdf_scanned"
    http_status = 422
