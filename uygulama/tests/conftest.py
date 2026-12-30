"""Shared test setup.

``app.main`` builds the application at import time, which requires valid
configuration. The defaults below are set before any test module is imported,
so tests never depend on a developer's local ``.env`` file.

Fixtures:
    settings    Settings that ignore any local .env file.
    app         A fresh FastAPI application.
    client      ``TestClient`` for ``app``.
    error_app   ``app`` plus dummy routes that raise every kind of error.
    error_client  ``TestClient`` for ``error_app`` that returns HTTP 500 responses
                instead of re-raising unhandled exceptions (like a real server).
    log_stream  Buffer receiving everything the PII-free log handler writes.
"""

import io
import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("CORS_ALLOWED_ORIGINS", "http://localhost:8501")

import pytest  # noqa: E402
from fastapi import APIRouter, FastAPI, HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import BaseModel, SecretStr  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.core.context import request_id_ctx  # noqa: E402
from app.core.exceptions import BaseAppException, ParsingError, ValidationAppError  # noqa: E402
from app.core.llm import LLMUnavailableError  # noqa: E402
from app.core.logging_config import configure_logging  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.changed import Selection, changed_paths, read_tests, select  # noqa: E402
from tests.speed import is_slow  # noqa: E402

ALLOWED_ORIGIN = "http://localhost:8501"
# Stands in for CV content: must never appear in a response body or a log line.
SECRET_TEXT = "SECRET-CV-TEXT ayse.yilmaz@example.com 0532 123 45 67"


class _Payload(BaseModel):
    email: str
    age: int


_PRIVATE_TEMP = pytest.StashKey[str]()
_CHANGED = pytest.StashKey[Selection]()


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--live",
        action="store_true",
        default=False,
        help="also run tests that call the real LLM API (needs OPENAI_API_KEY in .env)",
    )
    parser.addoption(
        "--changed",
        action="store_true",
        default=False,
        help="run only the tests of the files git reports as changed (the fast check of a card; "
        "the full run stays the gate before a push)",
    )


def pytest_configure(config: pytest.Config) -> None:
    """A parallel run (``pytest -n``): every worker gets a temp folder of its own.

    Workers share the machine's temp folder, and some tests look at what that folder holds before
    and after a conversion ("nothing was written"): another worker's files would fail them. The
    folder is also where ``tempfile`` and the child programs of a test write, so the answer is the
    same in a serial and in a parallel run.
    """
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    if worker:
        private = tempfile.mkdtemp(prefix=f"cookiez-{worker}-")
        tempfile.tempdir = private
        for name in ("TMP", "TEMP", "TMPDIR"):
            os.environ[name] = private
        config.stash[_PRIVATE_TEMP] = private
    if config.getoption("--changed"):  # every worker asks too, so all collect the same tests
        root = config.rootpath
        try:
            config.stash[_CHANGED] = select(changed_paths(root), read_tests(root))
        except RuntimeError as error:
            raise pytest.UsageError(str(error)) from None


def pytest_unconfigure(config: pytest.Config) -> None:
    private = config.stash.get(_PRIVATE_TEMP, None)
    if private:
        shutil.rmtree(private, ignore_errors=True)


def pytest_report_header(config: pytest.Config) -> str | None:
    chosen = config.stash.get(_CHANGED, None)
    if chosen is None:
        return None
    if chosen.everything:
        return "changed: a shared test file changed, so everything runs"
    return f"changed: {len(chosen.files)} test file(s) belong to the changed files"


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    refuse_test_names_that_are_too_long(items)
    for item in items:
        where = item.path.relative_to(config.rootpath).as_posix()
        item.add_marker(pytest.mark.slow if is_slow(where) else pytest.mark.fast)
    keep_the_changed_ones(config, items)
    if config.getoption("--live"):
        return
    skip_live = pytest.mark.skip(reason="live test: run with --live and OPENAI_API_KEY in .env")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip_live)


def keep_the_changed_ones(config: pytest.Config, items: list[pytest.Item]) -> None:
    """With ``--changed``: leave out the tests that do not belong to a changed file."""
    chosen = config.stash.get(_CHANGED, None)
    if chosen is None or chosen.everything:
        return
    kept = [
        item for item in items if item.path.relative_to(config.rootpath).as_posix() in chosen.files
    ]
    left = [item for item in items if item not in kept]
    if left:
        config.hook.pytest_deselected(items=left)
    items[:] = kept


@pytest.fixture
def anyio_backend() -> str:
    """Run async tests on asyncio only."""
    return "asyncio"


@pytest.fixture
def settings() -> Settings:
    """Settings that ignore any local .env file."""
    return Settings(
        _env_file=None,
        environment="test",
        cors_allowed_origins=ALLOWED_ORIGIN,
        openai_api_key=None,
        database_url=SecretStr("sqlite+aiosqlite:///:memory:"),
        auth_bcrypt_rounds=4,  # the lowest cost: tests hash passwords by the hundred
    )


@pytest.fixture
def no_local_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A place with no ``.env`` and no ``OPENAI_API_KEY``, whatever the developer has set up.

    Scripts and helpers that call ``load_settings()`` read ``.env`` from the current folder: a
    test that expects "no key" must not depend on the key in the developer's own file.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


@pytest.fixture
def error_app(app: FastAPI) -> FastAPI:
    """The application plus dummy routes that raise every kind of error."""
    router = APIRouter(prefix="/__test__")

    @router.get("/parsing-error")
    def parsing_error() -> None:
        raise ParsingError("Could not parse the CV")

    @router.get("/validation-error")
    def validation_error() -> None:
        raise ValidationAppError("Data violates a rule")

    @router.get("/llm-error")
    def llm_error() -> None:
        raise LLMUnavailableError("LLM provider unavailable")

    @router.get("/custom-error")
    def custom_error() -> None:
        raise BaseAppException("Teapot", code="custom_code", http_status=418)

    @router.get("/boom")
    def boom() -> None:
        raise RuntimeError(SECRET_TEXT)

    @router.get("/http-error")
    def http_error() -> None:
        raise HTTPException(status_code=403, detail=SECRET_TEXT)

    @router.get("/request-id")
    def current_request_id() -> dict[str, str | None]:
        return {"request_id": request_id_ctx.get()}

    @router.post("/typed")
    def typed(payload: _Payload) -> dict[str, str]:
        return {"email": payload.email}

    app.include_router(router)
    return app


@pytest.fixture
def error_client(error_app: FastAPI) -> TestClient:
    return TestClient(error_app, raise_server_exceptions=False)


@pytest.fixture
def log_stream(error_app: FastAPI) -> Iterator[io.StringIO]:
    """Redirect the PII-free log handler into a buffer for the duration of a test."""
    buffer = io.StringIO()
    configure_logging("DEBUG", stream=buffer)
    yield buffer
    configure_logging("INFO")


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Remove every setting from the environment so each test starts clean."""
    for field_name in Settings.model_fields:
        monkeypatch.delenv(field_name.upper(), raising=False)
    return monkeypatch


# The name of the running test goes into an environment variable (PYTEST_CURRENT_TEST), and Windows
# allows 32,767 characters in one. A test parametrized with the bytes of a PDF has a name of tens of
# thousands, and fails in its set-up there (and nowhere else): give such parameters ``ids=``.
MAX_TEST_ID_CHARS = 4000


def refuse_test_names_that_are_too_long(items: list[pytest.Item]) -> None:
    too_long = [item.nodeid for item in items if len(item.nodeid) > MAX_TEST_ID_CHARS]
    if too_long:
        shown = "\n".join(f"  {len(name)} characters: {name[:100]}..." for name in too_long[:5])
        raise pytest.UsageError(
            f"{len(too_long)} test name(s) are over {MAX_TEST_ID_CHARS} characters (Windows cannot "
            f"hold more than 32,767 in an environment variable). Give the parameters ids=:\n{shown}"
        )


@pytest.fixture(autouse=True)
def _forget_job_searches() -> Iterator[None]:
    """The search memory lives in the process: no test sees the searches of another."""
    from app.services.jobs import cache

    for remembered in cache._shared.values():
        remembered.clear()
    yield
    for remembered in cache._shared.values():
        remembered.clear()


@pytest.fixture
def documented_formula(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The formula as it was made (10 points, at most 30): the contract examples hold its scores."""
    from app.core.config import get_settings

    monkeypatch.setenv("MISSING_MANDATORY_POINTS", "10")
    monkeypatch.setenv("MISSING_MANDATORY_MAX_POINTS", "30")
    monkeypatch.setenv("MISSING_PREFERRED_POINTS", "0")
    monkeypatch.setenv("MISSING_PREFERRED_MAX_POINTS", "0")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
