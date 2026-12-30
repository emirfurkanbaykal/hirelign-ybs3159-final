"""pdfplumber adapter for :class:`PdfTextExtractor`.

This is the ONLY module in the application that imports ``pdfplumber`` / ``pdfminer``.
It translates every library exception into a domain error from ``app.core.pdf``.

Privacy: the PDF is read from memory (``io.BytesIO``); nothing is written to disk and
nothing but counts and durations is logged. The log call below carries no content.
"""

import io
import logging
import time
from typing import Any
from urllib.parse import urlsplit

import pdfplumber
from pdfminer.pdfdocument import PDFEncryptionError
from pdfminer.pdftypes import resolve1
from pdfplumber.utils.exceptions import PdfminerException
from starlette.concurrency import run_in_threadpool

from app.core.pdf import (
    PdfCorruptError,
    PdfEncryptedError,
    PdfError,
    PdfScannedError,
)
from app.schemas.document import ExtractedDocument
from app.services.pdf.layout import LayoutConfig, Word, read_page
from app.services.pdf.normalize import has_unmapped_glyphs, normalize_line, readable_char_count
from app.services.pdf.validator import PdfValidator

logger = logging.getLogger(__name__)

_ALLOWED_LINK_SCHEMES = {"http", "https", "mailto", "tel"}
_MAX_LINK_LENGTH = 2048
_MAX_LINKS = 200


class PdfPlumberExtractor:
    """Reads text, links and reading order from a PDF with ``pdfplumber``."""

    def __init__(
        self,
        validator: PdfValidator,
        *,
        min_chars_per_page: int,
        layout: LayoutConfig | None = None,
    ) -> None:
        """Create the extractor.

        Args:
            validator: Checks type, size and page count.
            min_chars_per_page: A document whose average number of readable characters
                per page is below this value is treated as scanned (``PdfScannedError``).
            layout: Column detection thresholds; defaults are used when omitted.
        """
        self._validator = validator
        self._min_chars_per_page = min_chars_per_page
        self._layout = layout or LayoutConfig()

    async def extract(self, data: bytes) -> ExtractedDocument:
        """Extract text, links and warnings. See :class:`PdfTextExtractor`."""
        # Cheap checks first: a rejected file never reaches the (CPU-bound) parser.
        self._validator.validate(data)
        # pdfplumber is synchronous: run it in a worker thread, not on the event loop.
        return await run_in_threadpool(self._extract_sync, data)

    # --- synchronous work (runs in a worker thread) -------------------------------

    def _extract_sync(self, data: bytes) -> ExtractedDocument:
        started = time.perf_counter()
        try:
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                self._reject_if_encrypted(pdf)
                self._validator.validate_page_count(_declared_page_count(pdf))
                pages = pdf.pages
                self._validator.validate_page_count(len(pages))
                if not pages:
                    raise PdfCorruptError("The PDF contains no pages.")
                document = self._read_document(pages)
        except PdfError:
            raise
        except Exception as error:
            raise _translate_library_error(error) from None

        logger.info(
            "pdf_extracted pages=%d chars=%d links=%d warnings=%d duration_ms=%d",
            document.page_count,
            sum(readable_char_count(text) for text in document.pages),
            len(document.links),
            len(document.warnings),
            int((time.perf_counter() - started) * 1000),
        )
        return document

    @staticmethod
    def _reject_if_encrypted(pdf: Any) -> None:
        # Any encrypted PDF is refused, even one that opens without a password
        # (owner password only). The application never tries passwords.
        if pdf.doc.encryption is not None:
            raise PdfEncryptedError(
                "The PDF is encrypted or password-protected. Remove the protection "
                "and upload it again."
            )

    def _read_document(self, pages: list[Any]) -> ExtractedDocument:
        texts: list[str] = []
        warnings: list[str] = []
        raw_links: list[str] = []

        for number, page in enumerate(pages, start=1):
            words = _page_words(page)
            reading = read_page(
                words,
                page_x0=float(page.bbox[0]),
                page_width=float(page.bbox[2] - page.bbox[0]),
                config=self._layout,
            )
            lines = [line for line in (normalize_line(raw) for raw in reading.lines) if line]
            text = "\n".join(lines)
            texts.append(text)

            warnings.extend(f"Page {number}: {note}" for note in reading.warnings)
            if readable_char_count(text) == 0:
                warnings.append(
                    f"Page {number}: no readable text was found (the page may contain only images)."
                )
            if has_unmapped_glyphs(text):
                warnings.append(
                    f"Page {number}: some characters could not be mapped to text "
                    "and may be unreadable."
                )
            raw_links.extend(_page_links(page, warnings, number))
            page.flush_cache()

        total_chars = sum(readable_char_count(text) for text in texts)
        if total_chars / len(texts) < self._min_chars_per_page:
            raise PdfScannedError(
                "This PDF contains no selectable text (it looks scanned, image-only or "
                "unreadable). Upload a text-based PDF; scanned documents are not supported yet."
            )

        links, dropped = _clean_links(raw_links)
        if dropped:
            warnings.append(
                f"{dropped} link(s) were ignored (unsupported type, too long, or too many)."
            )
        return ExtractedDocument(
            pages=texts,
            full_text="\n\n".join(texts),
            page_count=len(texts),
            has_text_layer=total_chars > 0,
            links=links,
            warnings=warnings,
        )


# --- helpers ------------------------------------------------------------------------


def _declared_page_count(pdf: Any) -> int:
    """Page count from the document catalog (cheap); 0 when it cannot be determined."""
    try:
        pages_node = resolve1(pdf.doc.catalog["Pages"])
        count = resolve1(pages_node.get("Count"))
    except Exception:
        return 0
    return count if isinstance(count, int) and count > 0 else 0


def _ghost_spaces(chars: list[dict[str, Any]]) -> set[int]:
    """The space glyphs that lie under a letter (their places in ``chars``).

    A PDF whose text was edited can keep the spaces of the old text under the new letters. They
    are not seen, and they are no gap: read as one, they cut a word in two ("a n" for "an").
    """
    letters: dict[int, list[dict[str, Any]]] = {}
    for char in chars:
        if not char["text"].isspace():
            letters.setdefault(round(char["top"]), []).append(char)
    ghosts: set[int] = set()
    for place, space in enumerate(chars):
        width = space["x1"] - space["x0"]
        if not space["text"].isspace() or width <= 0:
            continue
        row = round(space["top"])
        near = (char for top in range(row - 2, row + 3) for char in letters.get(top, ()))
        if any(
            min(space["x1"], char["x1"]) - max(space["x0"], char["x0"]) > width / 2 for char in near
        ):
            ghosts.add(place)
    return ghosts


def _page_words(page: Any) -> list[Word]:
    words: list[Word] = []
    ghosts = _ghost_spaces(page.chars)
    if ghosts:
        hidden = {id(page.chars[place]) for place in ghosts}
        page = page.filter(lambda item: id(item) not in hidden)
    for item in page.extract_words(x_tolerance=3, y_tolerance=3, keep_blank_chars=False):
        text = str(item["text"])
        if text.strip():
            words.append(
                Word(
                    text=text,
                    x0=float(item["x0"]),
                    x1=float(item["x1"]),
                    top=float(item["top"]),
                    bottom=float(item["bottom"]),
                )
            )
    return words


def _page_links(page: Any, warnings: list[str], number: int) -> list[str]:
    try:
        return [str(link["uri"]) for link in page.hyperlinks if link.get("uri")]
    except Exception:
        warnings.append(f"Page {number}: links could not be read.")
        return []


def _clean_links(raw_links: list[str]) -> tuple[list[str], int]:
    """Keep safe, unique links in order of appearance; return them and the dropped count."""
    links: list[str] = []
    dropped = 0
    for raw in raw_links:
        uri = raw.strip()
        if uri in links:
            continue
        try:
            scheme = urlsplit(uri).scheme.lower()
        except ValueError:
            scheme = ""
        unsafe = (
            scheme not in _ALLOWED_LINK_SCHEMES
            or len(uri) > _MAX_LINK_LENGTH
            or any(ord(char) < 32 or char.isspace() for char in uri)
            or len(links) >= _MAX_LINKS
        )
        if unsafe:
            dropped += 1
        else:
            links.append(uri)
    return links, dropped


def _translate_library_error(error: Exception) -> PdfError:
    """Map any pdfplumber/pdfminer failure to a domain error (no library type leaks)."""
    cause = error.args[0] if isinstance(error, PdfminerException) and error.args else error
    if isinstance(error, PDFEncryptionError) or isinstance(cause, PDFEncryptionError):
        return PdfEncryptedError(
            "The PDF is encrypted or password-protected. Remove the protection and upload it again."
        )
    return PdfCorruptError("The PDF file is damaged or malformed and cannot be read.")
