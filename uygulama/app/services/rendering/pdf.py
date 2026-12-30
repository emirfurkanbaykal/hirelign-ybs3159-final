"""HTML to PDF with WeasyPrint: in memory, off the event loop, nothing written to disk.

What this module guarantees (and the tests check):

* **Zero disk persistence.** The PDF is made as bytes (``write_pdf()`` without a target) and
  handed back as an ``io.BytesIO`` positioned at 0, ready for a ``StreamingResponse``. No file, no
  temporary file, no path appears in this module. A CV is personal data (KVKK/GDPR): it must not
  land on the server's disk.
* **Not on the event loop.** Rendering is synchronous and CPU-bound, so it runs in a worker
  thread (``run_in_threadpool``), and at most ``PDF_MAX_CONCURRENT_RENDERS`` run at once, so a
  burst of requests cannot exhaust the threads or the memory of the server.
* **A text document, not a picture.** The PDF holds vector text with embedded fonts (selectable
  and copyable), and it is a *tagged* PDF: the headings, paragraphs and list items of the HTML are
  kept as the document's logical structure, which is what ATS parsers read.
* **Closed to the outside.** The engine is not allowed to fetch anything (no ``file:``, no
  ``http:``): a document cannot pull a local file or a web address into the PDF.
* **Loaded when needed.** WeasyPrint needs native libraries (Pango). If they are missing the rest of
  the application still starts, and the first PDF fails with a clear ``PdfEngineUnavailableError``.

Privacy: the document is never logged and never part of an error message; log lines hold sizes and
durations.
"""

import io
import logging
import threading
import time
from collections.abc import Callable
from typing import Any, Protocol

import anyio
from fastapi.concurrency import run_in_threadpool

from app.core.phrasing import Language
from app.core.rendering import CVRenderer, PdfEngineUnavailableError, RenderingError
from app.schemas.cv import CV
from app.services.rendering.windows_libraries import find_windows_libraries

logger = logging.getLogger(__name__)

MAX_HTML_CHARS = 2_000_000
PDF_MEDIA_TYPE = "application/pdf"

INSTALL_HINT = (
    "WeasyPrint needs the Pango libraries. Windows: install MSYS2, run "
    "'pacman -S mingw-w64-x86_64-pango' (or mingw-w64-ucrt-x86_64-pango) in its shell; "
    "C:\\msys64\\ucrt64\\bin and C:\\msys64\\mingw64\\bin are found by themselves, or set "
    "WEASYPRINT_DLL_DIRECTORIES to the folder. Debian/Ubuntu: apt install libpango-1.0-0 "
    "libpangoft2-1.0-0 fonts-liberation. See the README."
)


class PdfEngine(Protocol):
    """A synchronous HTML-to-PDF engine."""

    version: str

    def html_to_pdf(self, html: str) -> bytes:
        """The PDF of ``html`` as bytes (CPU-bound)."""
        ...


class WeasyPrintEngine:
    """WeasyPrint, loaded now (so a missing library is reported now)."""

    def __init__(self) -> None:
        """Load WeasyPrint.

        Raises:
            PdfEngineUnavailableError: WeasyPrint or one of the libraries it needs is missing.
        """
        find_windows_libraries()
        try:
            import weasyprint
        except (ImportError, OSError) as error:
            raise PdfEngineUnavailableError(
                f"The PDF engine (WeasyPrint) could not be loaded: {error}. {INSTALL_HINT}"
            ) from error
        self._weasyprint = weasyprint
        # No protocol is allowed: the document may not load a file or an address into the PDF.
        self._fetcher = weasyprint.URLFetcher(allowed_protocols=())
        self.version: str = weasyprint.__version__

    def html_to_pdf(self, html: str) -> bytes:
        """The tagged PDF of ``html``, as bytes (no target: nothing touches the disk)."""
        document = self._weasyprint.HTML(string=html, url_fetcher=self._fetcher)
        pdf: bytes | None = document.write_pdf(pdf_tags=True)
        if pdf is None:
            raise RenderingError("The PDF engine returned no document")
        return pdf


class WeasyPrintConverter:
    """Converts HTML to a PDF in a worker thread, a few at a time."""

    def __init__(
        self,
        *,
        max_concurrent: int = 2,
        engine_factory: Callable[[], PdfEngine] = WeasyPrintEngine,
    ) -> None:
        """Create the converter (the engine is loaded on first use).

        Args:
            max_concurrent: How many PDFs may be made at the same time.
            engine_factory: Creates the engine (a test double in the unit tests).

        Raises:
            ValueError: ``max_concurrent`` is below 1.
        """
        if max_concurrent < 1:
            raise ValueError("max_concurrent must be at least 1")
        self._factory = engine_factory
        self.max_concurrent = max_concurrent
        self._engine: PdfEngine | None = None
        self._lock = threading.Lock()
        self._slots = anyio.Semaphore(max_concurrent)

    def ensure_available(self) -> str:
        """Load the engine now and return its version (for a start-up or health check).

        Raises:
            PdfEngineUnavailableError: The PDF engine cannot be loaded.
        """
        return self._get_engine().version

    async def convert(self, html: str) -> io.BytesIO:
        """The PDF of ``html`` as an in-memory stream. See :class:`HtmlToPdfConverter`."""
        if not html.strip():
            raise RenderingError("There is no document to convert")
        if len(html) > MAX_HTML_CHARS:
            raise RenderingError("The document is too large to convert")
        started = time.perf_counter()
        async with self._slots:
            data = await run_in_threadpool(self._convert_blocking, html)
        logger.info(
            "pdf_rendered html_chars=%d pdf_bytes=%d duration_ms=%d",
            len(html),
            len(data),
            int((time.perf_counter() - started) * 1000),
        )
        return io.BytesIO(data)

    def _get_engine(self) -> PdfEngine:
        with self._lock:
            if self._engine is None:
                self._engine = self._factory()
            return self._engine

    def _convert_blocking(self, html: str) -> bytes:
        """Runs in a worker thread."""
        engine = self._get_engine()
        try:
            data = engine.html_to_pdf(html)
        except RenderingError:
            raise
        except Exception as error:  # the engine's failures are many and not ours to enumerate
            logger.error("pdf_render_failed error_type=%s", type(error).__name__)
            raise RenderingError("The PDF could not be generated") from error
        if not data.startswith(b"%PDF-"):
            raise RenderingError("The PDF engine returned something that is not a PDF")
        return data


class PdfResumeRenderer:
    """The Harvard HTML of a CV, converted to a PDF: the whole path from CV to bytes."""

    def __init__(self, html: CVRenderer, converter: Any) -> None:
        """Create the renderer from an HTML renderer and an HTML-to-PDF converter."""
        self._html = html
        self._converter = converter

    async def render_pdf(
        self, cv: CV, *, language: Language = "en", include_references: bool = True
    ) -> io.BytesIO:
        """The CV as a PDF stream. See :class:`app.core.rendering.CVPdfRenderer`."""
        html = self._html.render_html(cv, language=language, include_references=include_references)
        stream: io.BytesIO = await self._converter.convert(html)
        return stream
