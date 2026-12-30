"""The PDF converter without the real engine: threads, limits, errors, memory, streaming."""

import ast
import builtins
import io
import logging
import threading
import time
from pathlib import Path
from typing import Any

import anyio
import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.rendering import (
    CVPdfRenderer,
    HtmlToPdfConverter,
    PdfEngineUnavailableError,
    RenderingError,
)
from app.schemas.cv import CV
from app.services.rendering import (
    HarvardHtmlRenderer,
    PdfResumeRenderer,
    WeasyPrintConverter,
    build_pdf_renderer,
)
from app.services.rendering.pdf import MAX_HTML_CHARS
from scripts.render_cv import SAMPLE_CV

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parent.parent
PDF_MODULE = ROOT / "app" / "services" / "rendering" / "pdf.py"


class StubEngine:
    """An engine that records how it is called; its PDF is the HTML behind a PDF header."""

    version = "stub-1.0"

    def __init__(
        self, delay: float = 0.0, fail: Exception | None = None, output: bytes | None = None
    ) -> None:
        self.delay, self.fail, self.output = delay, fail, output
        self.threads: list[threading.Thread] = []
        self.calls = 0
        self.peak = 0
        self._active = 0
        self._lock = threading.Lock()

    def html_to_pdf(self, html: str) -> bytes:
        with self._lock:
            self.calls += 1
            self._active += 1
            self.peak = max(self.peak, self._active)
            self.threads.append(threading.current_thread())
        try:
            time.sleep(self.delay)
            if self.fail is not None:
                raise self.fail
            return self.output if self.output is not None else b"%PDF-1.7\n" + html.encode("utf-8")
        finally:
            with self._lock:
                self._active -= 1


def converter_for(engine: StubEngine, limit: int = 2) -> WeasyPrintConverter:
    return WeasyPrintConverter(max_concurrent=limit, engine_factory=lambda: engine)


# === the result: an in-memory stream ==================================================


async def test_the_result_is_an_in_memory_stream_at_position_zero() -> None:
    stream = await converter_for(StubEngine()).convert("<p>hello</p>")

    assert isinstance(stream, io.BytesIO) and stream.tell() == 0
    assert stream.read() == b"%PDF-1.7\n<p>hello</p>"


async def test_every_call_gives_its_own_stream() -> None:
    converter = converter_for(StubEngine())

    first, second = await converter.convert("<p>a</p>"), await converter.convert("<p>b</p>")

    assert first is not second and first.getvalue() != second.getvalue()


async def test_the_streams_can_be_served_by_a_streaming_response() -> None:
    converter = converter_for(StubEngine())
    app = FastAPI()

    @app.get("/pdf")
    async def pdf() -> StreamingResponse:
        stream = await converter.convert("<p>Çağrı</p>")
        return StreamingResponse(stream, media_type="application/pdf")

    response = TestClient(app).get("/pdf")

    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    assert response.content == "%PDF-1.7\n<p>Çağrı</p>".encode()


def test_the_converters_satisfy_the_interfaces() -> None:
    converter = converter_for(StubEngine())

    assert isinstance(converter, HtmlToPdfConverter)
    assert isinstance(PdfResumeRenderer(HarvardHtmlRenderer(), converter), CVPdfRenderer)


# === not on the event loop ============================================================


async def test_the_engine_runs_in_a_worker_thread_not_on_the_event_loop() -> None:
    engine = StubEngine()

    await converter_for(engine).convert("<p>x</p>")

    assert engine.threads and threading.current_thread() not in engine.threads


async def test_the_event_loop_keeps_running_while_a_pdf_is_made() -> None:
    ticks = 0

    async def ticker() -> None:
        nonlocal ticks
        while True:
            await anyio.sleep(0.01)
            ticks += 1

    async with anyio.create_task_group() as group:
        group.start_soon(ticker)
        await converter_for(StubEngine(delay=0.3)).convert("<p>x</p>")
        group.cancel_scope.cancel()

    assert ticks >= 15


async def test_the_same_work_done_on_the_loop_would_have_blocked_it() -> None:
    """The control of the test above: it can tell a blocked loop from a free one."""
    ticks = 0

    async def ticker() -> None:
        nonlocal ticks
        while True:
            await anyio.sleep(0.01)
            ticks += 1

    async with anyio.create_task_group() as group:
        group.start_soon(ticker)
        await anyio.sleep(0)
        StubEngine(delay=0.3).html_to_pdf("<p>x</p>")  # inline: blocks the loop
        group.cancel_scope.cancel()

    assert ticks <= 2


@pytest.mark.parametrize(("limit", "peak"), [(1, 1), (2, 2), (3, 3)])
async def test_at_most_the_allowed_number_of_pdfs_are_made_at_once(limit: int, peak: int) -> None:
    engine = StubEngine(delay=0.15)
    converter = converter_for(engine, limit)

    async with anyio.create_task_group() as group:
        for number in range(6):
            group.start_soon(converter.convert, f"<p>{number}</p>")

    assert engine.calls == 6 and engine.peak == peak


async def test_concurrent_documents_do_not_get_mixed_up() -> None:
    converter = converter_for(StubEngine(delay=0.05), limit=3)
    results: dict[str, bytes] = {}

    async def run(name: str) -> None:
        results[name] = (await converter.convert(f"<h1>{name}</h1>")).getvalue()

    async with anyio.create_task_group() as group:
        for name in ("alice", "bob", "carol", "dave"):
            group.start_soon(run, name)

    assert (
        all(results[name].endswith(f"<h1>{name}</h1>".encode()) for name in results)
        and len(results) == 4
    )


def test_the_limit_must_be_at_least_one() -> None:
    with pytest.raises(ValueError, match="max_concurrent"):
        WeasyPrintConverter(max_concurrent=0)


def test_the_limit_comes_from_the_settings(settings: Settings) -> None:
    renderer = build_pdf_renderer(settings.model_copy(update={"pdf_max_concurrent_renders": 3}))

    assert isinstance(renderer, PdfResumeRenderer)
    assert renderer._converter.max_concurrent == 3


# === the engine is loaded when needed =================================================


async def test_the_engine_is_loaded_on_first_use_and_only_once() -> None:
    created: list[StubEngine] = []

    def factory() -> StubEngine:
        created.append(StubEngine())
        return created[-1]

    converter = WeasyPrintConverter(engine_factory=factory)
    assert created == []  # nothing is loaded at construction: the application starts without it

    for _ in range(3):
        await converter.convert("<p>x</p>")

    assert len(created) == 1 and created[0].calls == 3


def test_the_version_of_the_engine_can_be_asked_for_a_health_check() -> None:
    assert converter_for(StubEngine()).ensure_available() == "stub-1.0"


def unavailable() -> StubEngine:
    raise PdfEngineUnavailableError("no pango. Windows: install MSYS2")


async def test_a_missing_engine_gives_a_clear_service_unavailable_error() -> None:
    converter = WeasyPrintConverter(engine_factory=unavailable)

    with pytest.raises(PdfEngineUnavailableError) as error:
        await converter.convert("<p>x</p>")

    assert error.value.code == "pdf_engine_unavailable" and error.value.http_status == 503
    with pytest.raises(PdfEngineUnavailableError):
        converter.ensure_available()


class FailingLoader:
    """An import hook that makes ``import weasyprint`` fail the way a missing Pango does."""

    def __init__(self, error: Exception) -> None:
        self._error = error

    def find_spec(self, name: str, path: Any = None, target: Any = None) -> None:
        if name == "weasyprint":
            raise self._error


@pytest.mark.parametrize(
    "error",
    [
        ImportError("No module named 'weasyprint'"),
        OSError("cannot load library 'libgobject-2.0-0': error 0x7e"),  # what Windows says
    ],
)
def test_the_real_engine_reports_a_missing_library_with_install_instructions(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    import sys

    from app.services.rendering.pdf import INSTALL_HINT, WeasyPrintEngine

    monkeypatch.delitem(sys.modules, "weasyprint", raising=False)
    monkeypatch.setattr(sys, "meta_path", [FailingLoader(error), *sys.meta_path])

    with pytest.raises(PdfEngineUnavailableError) as raised:
        WeasyPrintEngine()

    assert "MSYS2" in INSTALL_HINT and "pacman -S mingw-w64-x86_64-pango" in INSTALL_HINT
    assert (
        "WEASYPRINT_DLL_DIRECTORIES" in raised.value.message and str(error) in raised.value.message
    )
    assert raised.value.__cause__ is error


# === failures =========================================================================


@pytest.mark.parametrize("html", ["", "   \n\t "])
async def test_an_empty_document_is_refused_without_calling_the_engine(html: str) -> None:
    engine = StubEngine()

    with pytest.raises(RenderingError, match="no document"):
        await converter_for(engine).convert(html)

    assert engine.calls == 0


async def test_a_document_that_is_too_large_is_refused() -> None:
    engine = StubEngine()

    with pytest.raises(RenderingError, match="too large"):
        await converter_for(engine).convert("x" * (MAX_HTML_CHARS + 1))

    assert engine.calls == 0
    await converter_for(engine).convert("x" * MAX_HTML_CHARS)  # the limit itself is allowed


@pytest.mark.parametrize(
    "failure",
    [ValueError("SECRET-CV-TEXT"), OSError("SECRET-CV-TEXT"), RuntimeError("SECRET-CV-TEXT")],
)
async def test_an_engine_failure_is_a_rendering_error_that_does_not_leak_the_document(
    failure: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG), pytest.raises(RenderingError) as error:
        await converter_for(StubEngine(fail=failure)).convert("<p>SECRET-CV-TEXT</p>")

    assert (
        error.value.message == "The PDF could not be generated" and error.value.__cause__ is failure
    )
    assert "SECRET-CV-TEXT" not in str(error.value) and "SECRET-CV-TEXT" not in caplog.text
    assert "pdf_render_failed error_type=" + type(failure).__name__ in caplog.text


async def test_a_rendering_error_of_the_engine_keeps_its_own_message() -> None:
    with pytest.raises(RenderingError) as error:
        await converter_for(
            StubEngine(fail=RenderingError("The PDF engine returned no document"))
        ).convert("<p>x</p>")

    assert error.value.message == "The PDF engine returned no document"


@pytest.mark.parametrize("output", [b"", b"<html>not a pdf</html>", b"PDF-1.7"])
async def test_something_that_is_not_a_pdf_is_refused(output: bytes) -> None:
    with pytest.raises(RenderingError, match="not a PDF"):
        await converter_for(StubEngine(output=output)).convert("<p>x</p>")


async def test_a_failure_does_not_block_the_next_document() -> None:
    engine = StubEngine(fail=ValueError("boom"))
    converter = converter_for(engine, limit=1)

    with pytest.raises(RenderingError):
        await converter.convert("<p>x</p>")
    engine.fail = None

    assert (await converter.convert("<p>y</p>")).getvalue().endswith(b"<p>y</p>")


async def test_only_sizes_and_durations_are_logged(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        await converter_for(StubEngine()).convert("<p>PRIVATE-NAME</p>")

    assert "pdf_rendered html_chars=19 pdf_bytes=28 duration_ms=" in caplog.text
    assert "PRIVATE-NAME" not in caplog.text


# === the Harvard HTML is what gets converted ==========================================


class CapturingConverter:
    def __init__(self) -> None:
        self.html: list[str] = []

    async def convert(self, html: str) -> io.BytesIO:
        self.html.append(html)
        return io.BytesIO(b"%PDF-1.7 captured")


@pytest.mark.parametrize("language", ["en", "tr"])
async def test_the_pdf_is_made_from_the_harvard_template(language: Any) -> None:
    cv = CV.model_validate(SAMPLE_CV)
    capture = CapturingConverter()

    stream = await PdfResumeRenderer(HarvardHtmlRenderer(), capture).render_pdf(
        cv, language=language
    )

    assert capture.html == [HarvardHtmlRenderer().render_html(cv, language=language)]
    assert stream.read() == b"%PDF-1.7 captured"


# === zero disk persistence ============================================================


def test_the_module_has_no_way_to_write_a_file() -> None:
    tree = ast.parse(PDF_MODULE.read_text("utf-8"))
    imported = {
        a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
    }
    imported |= {
        n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module
    }
    calls = {
        n.func.id
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    }
    attributes = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}

    assert not imported & {"tempfile", "pathlib", "os", "shutil", "glob", "pickle", "sqlite3"}
    assert "open" not in calls and not attributes & {
        "write_bytes",
        "write_text",
        "open",
        "mkstemp",
        "NamedTemporaryFile",
    }


def test_the_pdf_is_asked_for_without_a_target() -> None:
    tree = ast.parse(PDF_MODULE.read_text("utf-8"))
    calls = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "write_pdf"
    ]

    assert len(calls) == 1
    assert calls[0].args == [] and [k.arg for k in calls[0].keywords] == ["pdf_tags"]


async def test_a_conversion_writes_no_file_and_asks_for_no_temporary_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    writes: list[str] = []
    real_open = builtins.open

    def watching(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        if any(flag in mode for flag in "wax+"):
            writes.append(str(file))
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", watching)
    monkeypatch.chdir(tmp_path)

    await converter_for(StubEngine()).convert("<p>x</p>")

    assert writes == [] and list(tmp_path.iterdir()) == []
    with open(
        tmp_path / "canary", "w"
    ) as handle:  # the watcher does see writes: this test can fail
        handle.write("x")
    assert writes == [str(tmp_path / "canary")]
