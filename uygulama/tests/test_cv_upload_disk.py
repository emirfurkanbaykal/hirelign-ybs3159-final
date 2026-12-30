"""A CV is never written to the disk: the guard that proves it, and the proof."""

import ast
import contextlib
import inspect
import os
import tempfile
from pathlib import Path

import pytest
from fastapi import FastAPI, UploadFile
from fastapi.testclient import TestClient

from app.api.routes.cv import parse_cv
from tests.cv_samples import MIXED_LANGUAGE_CV_TEXT
from tests.cv_upload_helpers import URL, make_upload_app
from tests.disk_guard import DiskWriteAttempt, forbid_disk_writes
from tests.pdf_factory import text_pdf_with_photo

ROOT = Path(__file__).resolve().parent.parent
MIB = 1024 * 1024

# === the guard itself: it must catch what it claims to catch =========================


def test_the_guard_refuses_a_file_opened_for_writing(tmp_path: Path) -> None:
    target = tmp_path / "secret.txt"

    with (  # noqa: SIM117
        pytest.raises(AssertionError, match="opened for writing"),
        forbid_disk_writes(),
    ):
        with pytest.raises(DiskWriteAttempt):
            open(target, "w")  # noqa: SIM115

    assert not target.exists()  # refused, not only noticed


@pytest.mark.parametrize(
    "attempt",
    [
        lambda p: open(p / "a", "wb"),  # noqa: SIM115
        lambda p: open(p / "b", "a"),  # noqa: SIM115
        lambda p: open(p / "c", "x"),  # noqa: SIM115
        lambda p: open(p / "d", "r+") if (p / "d").touch() is None else None,  # noqa: SIM115
        lambda p: os.open(p / "e", os.O_WRONLY | os.O_CREAT),
        lambda p: (p / "f").write_bytes(b"x"),
        lambda p: (p / "g").write_text("x"),
        lambda p: tempfile.TemporaryFile(),  # noqa: SIM115
        lambda p: tempfile.NamedTemporaryFile(),  # noqa: SIM115
        lambda p: tempfile.mkstemp(),
        lambda p: tempfile.SpooledTemporaryFile(max_size=10).write(b"x" * 100),  # noqa: SIM115
    ],
)
def test_the_guard_sees_every_way_of_writing_a_file(tmp_path: Path, attempt) -> None:  # type: ignore[no-untyped-def]
    with (  # noqa: SIM117
        pytest.raises(AssertionError, match="opened for writing"),
        forbid_disk_writes(),
    ):
        with contextlib.suppress(DiskWriteAttempt):
            attempt(tmp_path)


def test_the_guard_lets_a_file_be_read_and_lets_nothing_else_through(tmp_path: Path) -> None:
    readable = tmp_path / "read.txt"
    readable.write_text("hello")  # (before the guard)

    with forbid_disk_writes():
        assert readable.read_text() == "hello"
        with open(readable, "rb") as handle:
            assert handle.read() == b"hello"
        assert os.path.exists(readable)


def test_the_guard_is_off_outside_the_block(tmp_path: Path) -> None:
    with forbid_disk_writes():
        pass

    (tmp_path / "later.txt").write_text("fine")
    assert (tmp_path / "later.txt").read_text() == "fine"


def test_the_guard_can_be_nested(tmp_path: Path) -> None:
    with forbid_disk_writes(), forbid_disk_writes():
        pass

    (tmp_path / "x").write_text("fine")


# === the control: the framework's own upload does write to the disk =================


def plain_upload_app() -> FastAPI:
    app = FastAPI()

    @app.post("/plain")
    async def plain(file: UploadFile) -> dict[str, int]:
        return {"bytes": len(await file.read())}

    return app


def post_plain(size: int) -> None:
    client = TestClient(plain_upload_app(), raise_server_exceptions=False)
    client.post("/plain", files={"file": ("cv.pdf", b"%PDF-" + b"x" * size, "application/pdf")})


def test_control_a_small_file_in_the_frameworks_upload_stays_in_memory() -> None:
    with forbid_disk_writes():
        post_plain(500_000)  # under the 1 MiB that Starlette keeps in memory


def test_control_a_file_over_1_mib_in_the_frameworks_upload_is_written_to_a_temporary_file() -> (
    None
):
    """Why this endpoint does not use ``UploadFile``: this is what it does to a 3 MB CV."""
    with pytest.raises(AssertionError, match="opened for writing"), forbid_disk_writes():
        post_plain(3 * MIB)


# === the proof: the CV endpoint, with a CV bigger than that =========================


@pytest.mark.parametrize("megabytes", [0.2, 3.0, 5.5])
def test_a_cv_of_any_size_is_read_without_one_write_to_the_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, megabytes: float
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)
    pdf = text_pdf_with_photo(MIXED_LANGUAGE_CV_TEXT.splitlines(), megabytes=megabytes)
    assert len(pdf) > (megabytes * MIB) * 0.9  # it really is that big

    with TestClient(upload.app) as client, forbid_disk_writes():
        response = client.post(
            URL, files={"file": ("cv.pdf", pdf, "application/pdf")}, headers=upload.headers
        )

    assert response.status_code == 200 and response.json()["contact"]["full_name"] == "Ayşe Yılmaz"


def test_the_framework_does_not_parse_the_upload_at_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import starlette.formparsers as formparsers

    calls: list[int] = []
    original = formparsers.MultiPartParser.parse

    async def spy(self):  # type: ignore[no-untyped-def]
        calls.append(1)
        return await original(self)

    monkeypatch.setattr(formparsers.MultiPartParser, "parse", spy)
    upload = make_upload_app(tmp_path, monkeypatch)

    with TestClient(upload.app) as client:
        client.post(
            URL,
            files={
                "file": ("cv.pdf", text_pdf_with_photo(["a"], megabytes=0.1), "application/pdf")
            },
            headers=upload.headers,
        )

    assert calls == []


def test_files_that_were_refused_are_not_written_either(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch, max_pdf_size_mb=0.05)
    too_big = b"%PDF-" + os.urandom(3 * MIB)
    word_file = b"PK\x03\x04" + os.urandom(40_000)  # inside the limit, but not a PDF
    not_multipart = {**upload.headers, "Content-Type": "multipart/form-data; boundary=x"}

    with TestClient(upload.app) as client, forbid_disk_writes():
        wrong_kind = client.post(
            URL,
            files={"file": ("cv.docx", word_file, "application/msword")},
            headers=upload.headers,
        )
        large = client.post(
            URL, files={"file": ("cv.pdf", too_big, "application/pdf")}, headers=upload.headers
        )
        broken = client.post(URL, content=b"--x\r\nnot multipart", headers=not_multipart)

    assert (wrong_kind.status_code, large.status_code, broken.status_code) == (415, 413, 400)


# === what the code says =============================================================

FORBIDDEN_NAMES = {
    "tempfile", "shutil", "NamedTemporaryFile", "SpooledTemporaryFile", "TemporaryFile",
    "TemporaryDirectory", "mkstemp", "mkdtemp", "write_bytes", "write_text",
}  # fmt: skip


def app_sources() -> list[Path]:
    return sorted((ROOT / "app").rglob("*.py"))


def is_a_pdf_read_from_memory(call: ast.Call) -> bool:
    """``pdfplumber.open(io.BytesIO(data))``: the one way the application opens anything."""
    return (
        isinstance(call.func, ast.Attribute)
        and call.func.attr == "open"
        and isinstance(call.func.value, ast.Name)
        and call.func.value.id == "pdfplumber"
        and len(call.args) == 1
        and isinstance(call.args[0], ast.Call)
        and ast.unparse(call.args[0].func) == "io.BytesIO"
    )


def is_a_network_request(call: ast.Call) -> bool:
    """``_OPENER.open(request, ...)``: the job search's HTTP client (urllib), not a file."""
    return (
        isinstance(call.func, ast.Attribute)
        and call.func.attr == "open"
        and isinstance(call.func.value, ast.Name)
        and call.func.value.id == "_OPENER"
    )


def test_no_module_of_the_application_can_write_a_file() -> None:
    offenders = []
    for path in app_sources():
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            names = set()
            if isinstance(node, ast.Import):
                names = {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = {node.module.split(".")[0]} | {alias.name for alias in node.names}
            elif isinstance(node, ast.Attribute):
                names = {node.attr}
            elif isinstance(node, ast.Name):
                names = {node.id}
            if names & FORBIDDEN_NAMES:
                where = f"{path.relative_to(ROOT)}:{getattr(node, 'lineno', 0)}"
                offenders.append(f"{where}: {names & FORBIDDEN_NAMES}")
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id == "open":
                    offenders.append(f"{path.relative_to(ROOT)}:{node.lineno}: open()")
                elif (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr == "open"
                    and not is_a_pdf_read_from_memory(node)
                    and not is_a_network_request(node)
                ):
                    offenders.append(f"{path.relative_to(ROOT)}:{node.lineno}: .open()")

    assert not offenders, offenders


def test_the_cv_route_takes_no_file_parameter_so_the_framework_never_sees_the_body() -> None:
    parameters = inspect.signature(parse_cv).parameters

    for name, parameter in parameters.items():
        text = str(parameter.annotation) + str(parameter.default)
        assert not any(word in text for word in ("UploadFile", "File(", "Form(", "Body(")), name
    assert "request" in parameters  # the body is read by hand, after the user is known
    assert list(parameters).index("user") < list(parameters).index("usage")  # the user comes first


def test_the_upload_reader_logs_nothing_and_knows_no_disk() -> None:
    source = (ROOT / "app" / "api" / "uploads.py").read_text("utf-8")
    code = "\n".join(
        line for line in source.splitlines() if not line.strip().startswith(("#", "*", '"""'))
    )

    assert "import logging" not in code and "logger" not in code and "print(" not in code


def test_the_documentation_page_still_offers_a_file_chooser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)

    operation = upload.app.openapi()["paths"][URL]["post"]

    schema = operation["requestBody"]["content"]["multipart/form-data"]["schema"]
    assert schema["properties"]["file"] == {
        "type": "string",
        "format": "binary",
        "description": "The CV, as a PDF.",
    }
