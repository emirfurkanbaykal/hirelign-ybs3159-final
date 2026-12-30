"""Rules of the web interface that must hold as it grows: separate from the API, and no disk."""

import ast
import builtins
import importlib.metadata
import re
import tempfile
from pathlib import Path
from typing import Any

import pytest

from frontend import flow
from tests.frontend_helpers import CV, PASSWORD, PDF, FakeBackend, client_for

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = sorted((ROOT / "frontend").glob("*.py"))

FORBIDDEN_IMPORTS = {
    "tempfile",
    "shutil",
    "pickle",
    "shelve",
    "sqlite3",
    "dbm",
    "zipfile",
    "tarfile",
}
FORBIDDEN_CALLS = {
    "open",
    "write_bytes",
    "write_text",
    "mkstemp",
    "mkdtemp",
    "NamedTemporaryFile",
    "TemporaryFile",
    "SpooledTemporaryFile",
    "TemporaryDirectory",
    "makedirs",
    "mkdir",
    "copyfileobj",
}


def parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def imported_roots(tree: ast.Module) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            roots.add(node.module.split(".")[0])
    return roots


def call_names(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                names.add(func.id)
            elif isinstance(func, ast.Attribute):
                names.add(func.attr)
    return names


def test_the_frontend_files_are_there() -> None:
    assert {p.name for p in FRONTEND} >= {"__init__.py", "app.py", "client.py", "config.py"}
    assert {"flow.py", "ui.py", "traffic.py", "markdown.py", "match.py"} <= {
        p.name for p in FRONTEND
    }


@pytest.mark.parametrize("path", FRONTEND, ids=lambda p: p.name)
def test_the_frontend_never_imports_the_api_or_its_database(path: Path) -> None:
    roots = imported_roots(parse(path))
    assert not roots & {"app", "sqlalchemy", "alembic", "fastapi", "requests"}, roots


@pytest.mark.parametrize("path", FRONTEND, ids=lambda p: p.name)
def test_the_frontend_has_no_way_to_write_a_file(path: Path) -> None:
    tree = parse(path)
    assert not imported_roots(tree) & FORBIDDEN_IMPORTS
    assert not call_names(tree) & FORBIDDEN_CALLS


@pytest.mark.parametrize("path", FRONTEND, ids=lambda p: p.name)
def test_nothing_is_cached_to_disk_or_across_sessions(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert "persist=" not in text
    assert "cache_data" not in text and "cache_resource" not in text


def test_the_api_does_not_depend_on_the_frontend() -> None:
    for path in (ROOT / "app").rglob("*.py"):
        assert "frontend" not in imported_roots(parse(path)), path


def test_the_password_box_has_no_key_so_it_is_not_a_named_state_entry() -> None:
    tree = parse(ROOT / "frontend" / "ui.py")
    boxes: list[ast.Call] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "text_input":
            kinds = {k.arg: k.value for k in node.keywords}
            if isinstance(kinds.get("type"), ast.Constant) and kinds["type"].value == "password":  # type: ignore[attr-defined]
                boxes.append(node)
    assert len(boxes) == 1
    assert "key" not in {k.arg for k in boxes[0].keywords}


def test_a_whole_session_writes_nothing_to_disk(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Sign in, accept, keep a file, parse, sign out: no file is opened for writing or created."""
    real_open = builtins.open
    attempts: list[str] = []

    def guarded_open(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        if any(flag in mode for flag in "wax+"):
            attempts.append(f"open({file!r}, {mode!r})")
        return real_open(file, mode, *args, **kwargs)

    def no_temp(*args: Any, **kwargs: Any) -> Any:
        attempts.append("tempfile")
        raise AssertionError("the interface must not create temporary files")

    monkeypatch.setattr(builtins, "open", guarded_open)
    for name in ("mkstemp", "mkdtemp", "NamedTemporaryFile", "TemporaryFile", "TemporaryDirectory"):
        monkeypatch.setattr(tempfile, name, no_temp)
    monkeypatch.chdir(tmp_path)

    backend = FakeBackend(accepted=False)
    client = client_for(backend)
    state: flow.State = {}
    flow.init_state(state)
    flow.store_upload(state, "cv.pdf", PDF, 5 * 1024 * 1024)
    flow.sign_in(state, client, "ada", PASSWORD)
    flow.accept_policy(state, client, explicit_consent=True, abroad_transfer=True)
    assert flow.parse_upload(state, client) == CV
    flow.sign_out(state)

    assert attempts == []
    assert list(tmp_path.iterdir()) == []


# === configuration files ==============================================================


def streamlit_config() -> str:
    return (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")


def test_streamlit_enforces_the_same_limit_as_the_page() -> None:
    match = re.search(r"^maxUploadSize\s*=\s*(\d+)\s*$", streamlit_config(), re.MULTILINE)
    assert match is not None
    from frontend.config import FrontendSettings

    default = FrontendSettings(_env_file=None).frontend_max_upload_mb
    assert float(match.group(1)) == default == 5.0


def test_streamlit_sends_no_statistics_and_shows_no_stack_traces() -> None:
    config = streamlit_config()
    assert re.search(r"^gatherUsageStats\s*=\s*false\s*$", config, re.MULTILINE)
    assert re.search(r'^showErrorDetails\s*=\s*"none"\s*$', config, re.MULTILINE)
    assert re.search(r"^enableXsrfProtection\s*=\s*true\s*$", config, re.MULTILINE)


def test_the_theme_color_is_not_a_traffic_light_color() -> None:
    match = re.search(r'^primaryColor\s*=\s*"#([0-9a-fA-F]{6})"\s*$', streamlit_config(), re.M)
    assert match is not None
    red, green, blue = (int(match.group(1)[i : i + 2], 16) for i in (0, 2, 4))
    assert blue > red and blue > green  # blue: red and green are for the traffic light


def test_the_installed_streamlit_is_the_pinned_one() -> None:
    pins = (ROOT / "requirements-frontend.txt").read_text(encoding="utf-8")
    match = re.search(r"^streamlit==(\S+)$", pins, re.MULTILINE)
    assert match is not None
    assert importlib.metadata.version("streamlit") == match.group(1)


def test_the_development_requirements_include_the_frontend_ones() -> None:
    dev = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    assert "-r requirements-frontend.txt" in dev
    assert "streamlit" not in (ROOT / "requirements.txt").read_text(encoding="utf-8")


def test_streamlit_secrets_are_never_committed() -> None:
    assert ".streamlit/secrets.toml" in (ROOT / ".gitignore").read_text(encoding="utf-8")


def test_the_new_settings_are_documented_in_the_example_env() -> None:
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    for name in (
        "BACKEND_URL",
        "FRONTEND_MAX_UPLOAD_MB",
        "BACKEND_TIMEOUT_SECONDS",
        "BACKEND_OPTIMIZE_TIMEOUT_SECONDS",
        "FRONTEND_MIN_JOB_TEXT_CHARS",
        "FRONTEND_MAX_JOB_TEXT_CHARS",
    ):
        assert name in example


@pytest.mark.parametrize("name", ["cv_edit.py", "editor.py", "optimize.py"])
def test_the_editor_never_logs_or_prints_what_the_person_typed(name: str) -> None:
    tree = parse(ROOT / "frontend" / name)
    called = call_names(tree)

    assert "print" not in called
    assert "logging" not in imported_roots(tree)
    assert not any(isinstance(n, ast.Name) and n.id == "logger" for n in ast.walk(tree))
