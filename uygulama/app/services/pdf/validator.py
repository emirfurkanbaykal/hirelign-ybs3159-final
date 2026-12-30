"""Cheap checks on an uploaded file before any PDF library touches it."""

from app.core.pdf import PdfTooLargeError, PdfTooManyPagesError, PdfUnsupportedTypeError

# The PDF specification allows the header anywhere in the first 1024 bytes.
_SIGNATURE = b"%PDF-"
_SIGNATURE_WINDOW = 1024


class PdfValidator:
    """Validates a PDF by its content and enforces the configured limits.

    The file name or extension is never considered: only the bytes count.
    """

    def __init__(self, *, max_size_bytes: int, max_pages: int) -> None:
        """Create a validator.

        Args:
            max_size_bytes: Largest accepted file size in bytes.
            max_pages: Largest accepted number of pages.
        """
        self._max_size_bytes = max_size_bytes
        self._max_pages = max_pages

    def validate(self, data: bytes) -> None:
        """Check type and size.

        Raises:
            PdfUnsupportedTypeError: Empty content, or no ``%PDF-`` signature.
            PdfTooLargeError: ``data`` is larger than the size limit.
        """
        if not data:
            raise PdfUnsupportedTypeError("The uploaded file is empty.")
        if len(data) > self._max_size_bytes:
            limit_mb = self._max_size_bytes / (1024 * 1024)
            raise PdfTooLargeError(f"The PDF is larger than the allowed size of {limit_mb:g} MB.")
        if _SIGNATURE not in data[:_SIGNATURE_WINDOW]:
            raise PdfUnsupportedTypeError("The uploaded file is not a PDF document.")

    def validate_page_count(self, page_count: int) -> None:
        """Check the number of pages.

        Raises:
            PdfTooManyPagesError: ``page_count`` is larger than the page limit.
        """
        if page_count > self._max_pages:
            raise PdfTooManyPagesError(
                f"The PDF has {page_count} pages; the maximum is {self._max_pages}."
            )
