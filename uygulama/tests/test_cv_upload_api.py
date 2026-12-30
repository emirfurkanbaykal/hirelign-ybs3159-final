"""POST /api/v1/cv/parse: a PDF in, the CV out, nothing of it kept (card S5-4)."""

import io
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from app.core.llm import (
    LLMConfigurationError,
    LLMParsingError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.core.llm.errors import LLMRateLimitError
from app.core.logging_config import configure_logging
from app.main import create_app
from app.schemas.cv import CV
from tests.asgi_harness import multipart
from tests.cv_samples import extraction_answer, mixed_language_cv_payload
from tests.cv_upload_helpers import (
    INPUT_TOKENS,
    MARKER,
    OUTPUT_TOKENS,
    URL,
    Upload,
    cv_pdf,
    good_answer,
    make_upload_app,
)
from tests.pdf_factory import (
    corrupt_pdf,
    encrypted_pdf,
    image_only_pdf,
    text_pdf,
    text_pdf_with_photo,
    truncated_pdf,
)

PDF = cv_pdf()
BAD_ITEM = extraction_answer({"work_experience": [{"bullet_points": [MARKER]}]})  # breaks a rule
EMPTY_CV = extraction_answer({})  # a CV with nothing in it: the parser asks again
NOT_A_CV = extraction_answer(None, is_cv=False)


@contextmanager
def watch_logs() -> Iterator[io.StringIO]:
    """The log as the application really writes it (through its PII-free handler)."""
    buffer = io.StringIO()
    configure_logging("DEBUG", stream=buffer)
    try:
        yield buffer
    finally:
        configure_logging("INFO")


def send(
    upload: Upload,
    data: bytes = PDF,
    *,
    filename: str = "cv.pdf",
    content_type: str | None = "application/pdf",
    headers: dict[str, str] | None = None,
    client: TestClient | None = None,
) -> Response:
    """Upload ``data`` and return the response."""
    chosen = upload.headers if headers is None else headers
    files = {"file": (filename, data, content_type)}
    if client is not None:
        answer: Response = client.post(URL, files=files, headers=chosen)
        return answer
    with TestClient(upload.app, raise_server_exceptions=False) as own:
        answer = own.post(URL, files=files, headers=chosen)
    return answer


def raw_post(upload: Upload, content_type: str, body: bytes) -> Response:
    headers = {**upload.headers, "Content-Type": content_type}
    with TestClient(upload.app, raise_server_exceptions=False) as client:
        answer: Response = client.post(URL, content=body, headers=headers)
    return answer


def usage_rows(tmp_path: Path) -> list[dict[str, object]]:
    with sqlite3.connect(tmp_path / "app.db") as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute("SELECT * FROM usage_logs ORDER BY id")]


def database_bytes(tmp_path: Path) -> bytes:
    """Everything the database holds, as it lies in its files (the journal included)."""
    return b"".join(path.read_bytes() for path in sorted(tmp_path.glob("app.db*")))


# === AC1: a PDF in, the parsed CV out ===============================================


def test_a_valid_pdf_gives_the_whole_parsed_cv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)

    response = send(upload)

    assert response.status_code == 200
    assert CV.model_validate(response.json()) == CV.model_validate(mixed_language_cv_payload())
    assert set(response.json()) == set(CV.model_fields)  # every field of the S1-2 schema is there


def test_the_text_of_the_pdf_is_what_reaches_the_model_and_only_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)

    send(upload)

    assert len(upload.llm.calls) == 1
    prompt = upload.llm.calls[0][2]
    assert "Yazılım Mühendisi" in prompt and upload.extractor.reads == 1


def test_a_cv_must_not_be_kept_by_a_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)

    assert send(upload).headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    ("filename", "content_type"),
    [
        ("cv.pdf", "application/pdf"),
        ("CV.PDF", "application/pdf"),
        ("Ayşe Yılmaz - Özgeçmiş (2026).pdf", "application/pdf"),
        ("cv.pdf", "application/x-pdf"),
        ("cv.pdf", "application/octet-stream"),
        ("my.cv.final.pdf", "application/pdf"),
    ],
)
def test_the_ways_a_client_may_name_and_type_a_pdf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, filename: str, content_type: str
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)

    assert send(upload, filename=filename, content_type=content_type).status_code == 200


def test_a_part_with_no_content_type_at_all_is_judged_by_its_name_and_its_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)
    content_type, head, data, tail = multipart(content_type=None, data=PDF)

    response = raw_post(upload, content_type, head + data + tail)

    assert response.status_code == 200


# === AC1 (protected): only an authenticated request is served =======================


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer nonsense"}, {"Authorization": "Basic dXNlcjpwYXNz"}],
)
def test_a_request_without_a_good_token_is_a_401_and_nothing_is_read_or_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, headers: dict[str, str]
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)

    response = send(upload, headers=headers)

    assert response.status_code == 401 and response.json()["code"] == "not_authenticated"
    assert upload.llm.calls == [] and upload.extractor.reads == 0 and usage_rows(tmp_path) == []


# === AC2: a file that is not a PDF is refused, and not parsed =======================

WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.mark.parametrize(
    ("filename", "content_type"),
    [
        ("cv.docx", WORD),
        ("cv.doc", "application/msword"),
        ("cv.jpg", "image/jpeg"),
        ("cv.png", "image/png"),
        ("cv.txt", "text/plain"),
        ("cv.html", "text/html"),
        ("cv.pdf", "image/jpeg"),  # a name that says PDF and a type that says otherwise
        ("cv.pdf", WORD),
        ("cv.pdf", "text/html"),
        ("cv", "application/pdf"),  # no extension
        ("cv.pdf.exe", "application/pdf"),
        ("pdf", "application/pdf"),
        (".pdf.", "application/pdf"),
    ],
)
def test_a_file_that_is_not_declared_a_pdf_is_a_415_before_any_byte_is_read_or_parsed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, filename: str, content_type: str
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)

    response = send(upload, filename=filename, content_type=content_type)

    assert response.status_code == 415 and response.json()["code"] == "pdf_unsupported_type"
    assert upload.llm.calls == [] and upload.extractor.reads == 0  # nothing was parsed
    assert usage_rows(tmp_path) == []  # and no operation took place


@pytest.mark.parametrize(
    ("label", "data"),
    [
        ("a Word file named .pdf", b"PK\x03\x04" + b"\x00" * 5000),
        ("a JPEG named .pdf", b"\xff\xd8\xff\xe0" + b"\x00" * 5000),
        ("text named .pdf", b"Ayse Yilmaz, software engineer" * 50),
        ("an empty file", b""),
        ("a PDF header too deep in the file", b"x" * 2000 + b"%PDF-1.4 "),
    ],
    ids=["word_file", "jpeg", "text", "empty", "signature_too_deep"],
)
def test_a_file_named_pdf_whose_bytes_are_not_one_is_a_415_and_the_model_is_never_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, label: str, data: bytes
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)

    response = send(upload, data)

    assert response.status_code == 415 and response.json()["code"] == "pdf_unsupported_type", label
    assert upload.llm.calls == []


@pytest.mark.parametrize(
    ("content_type", "body"),
    [
        ("application/json", b'{"file": "cv.pdf"}'),
        ("application/pdf", PDF),  # the bare PDF, not in a form
        ("application/x-www-form-urlencoded", b"file=cv.pdf"),
        ("text/plain", b"hello"),
        ("", PDF),
    ],
    ids=["json", "bare_pdf", "urlencoded", "plain_text", "no_content_type"],
)
def test_a_request_that_is_not_multipart_is_a_415(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content_type: str, body: bytes
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)

    response = raw_post(upload, content_type, body)

    assert response.status_code == 415 and response.json()["code"] == "unsupported_media_type"
    assert upload.llm.calls == []


def test_a_file_name_that_is_refused_is_not_repeated_in_the_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)

    response = send(upload, filename="Ayşe-Yılmaz-Secret-9981.docx", content_type=WORD)

    assert "Secret-9981" not in response.text and "Ayşe" not in response.text


# === 400: what is not even an upload ================================================


def bad_uploads(pdf: bytes) -> dict[str, tuple[str, bytes]]:
    """Requests that say multipart and are not one valid upload of one file: (type, body)."""
    ctype, head, data, tail = multipart(data=pdf)
    other_name = multipart(name="cv", data=pdf)
    with_field = multipart(data=pdf, extra_fields=(("note", "hi"),))
    nameless = multipart(filename=None, data=pdf)
    plain_field = multipart(filename=None, data=b"cv.pdf")
    note = '--BOUNDARY-7d8f\r\nContent-Disposition: form-data; name="note"\r\n\r\nhi\r\n'
    second_file = head.replace(b"cv.pdf", b"other.pdf") + data + b"\r\n"
    return {
        "no body": (ctype, b""),
        "no boundary": ("multipart/form-data", head + data + tail),
        "garbage": (ctype, b"\x00\x01 this is not multipart \xff"),
        "no file": (ctype, (note + "--BOUNDARY-7d8f--\r\n").encode()),
        "wrong field": (other_name[0], b"".join(other_name[1:])),
        "two files": (ctype, head + data + b"\r\n" + second_file + tail),
        "an extra field": (with_field[0], b"".join(with_field[1:])),
        "no file name": (nameless[0], b"".join(nameless[1:])),
        "never closed": (ctype, head + data),
        "a plain field called file": (plain_field[0], b"".join(plain_field[1:])),
    }


@pytest.mark.parametrize("label", list(bad_uploads(PDF)))
def test_a_malformed_or_wrong_upload_is_a_400_and_nothing_is_parsed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, label: str
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)
    content_type, body = bad_uploads(PDF)[label]

    response = raw_post(upload, content_type, body)

    assert response.status_code == 400 and response.json()["code"] == "bad_upload", label
    assert upload.llm.calls == [] and usage_rows(tmp_path) == []


def test_a_browser_that_chose_no_file_sends_an_empty_file_name_and_gets_a_400(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)

    response = send(upload, b"", filename="", content_type="application/octet-stream")

    assert response.status_code == 400 and response.json()["code"] == "bad_upload"


# === size ===========================================================================


def test_a_file_over_the_limit_is_a_413_and_one_under_it_is_served(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch, max_pdf_size_mb=0.05)  # 52,428 bytes
    small = text_pdf_with_photo(["Ayşe Yılmaz " * 10], megabytes=0.01)
    large = text_pdf_with_photo(["Ayşe Yılmaz " * 10], megabytes=0.2)
    assert len(small) < 52_428 < len(large)

    with TestClient(upload.app) as client:
        refused = send(upload, large, client=client)
        before = (upload.llm.calls[:], upload.extractor.reads)

    assert refused.status_code == 413 and refused.json()["code"] == "pdf_too_large"
    assert before == ([], 0)  # refused without being read
    assert "0.05 MB" in refused.json()["error"]


def test_a_pdf_with_too_many_pages_is_a_413(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)
    pages = text_pdf([[f"Page {number} " + "text " * 40] for number in range(1, 13)])

    response = send(upload, pages)

    assert response.status_code == 413 and response.json()["code"] == "pdf_too_many_pages"
    assert upload.llm.calls == []


# === what is wrong with the PDF or the model: a clear error, never a crash ==========


@pytest.mark.parametrize(
    ("label", "data", "status", "code"),
    [
        ("scanned", image_only_pdf(), 422, "pdf_scanned"),
        ("encrypted", encrypted_pdf(user_password="x"), 422, "pdf_encrypted"),
        ("corrupt", corrupt_pdf(), 422, "pdf_corrupt"),
        ("truncated", truncated_pdf(PDF), 422, "pdf_corrupt"),
    ],
    ids=["scanned", "encrypted", "corrupt", "truncated"],
)
def test_a_pdf_that_cannot_be_read_is_a_422_with_its_own_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, label: str, data: bytes, status: int, code: str
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)

    response = send(upload, data)

    assert (response.status_code, response.json()["code"]) == (status, code), label
    assert upload.llm.calls == []


@pytest.mark.parametrize(
    ("script", "status", "code"),
    [
        ([NOT_A_CV], 422, "cv_not_a_cv"),
        ([BAD_ITEM] * 3, 502, "cv_extraction_failed"),
        ([LLMUnavailableError("The AI model is unavailable.")], 503, "llm_unavailable"),
        ([LLMTimeoutError("The AI model took too long.")], 504, "llm_timeout"),
        ([LLMRateLimitError("The AI model is busy.")], 503, "llm_rate_limited"),
        ([LLMConfigurationError("The AI model is not set up.")], 500, "llm_configuration_error"),
        ([LLMParsingError("The model gave nothing usable.")] * 3, 502, "cv_extraction_failed"),
    ],
)
def test_a_model_that_fails_is_a_clear_error_with_a_code_and_a_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, script: list[object], status: int, code: str
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch, *script)

    response = send(upload)

    assert (response.status_code, response.json()["code"]) == (status, code)
    assert set(response.json()) == {"error", "code", "request_id"}


def test_an_installation_without_an_api_key_says_so_instead_of_crashing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)
    app = create_app(upload.settings)  # the real providers: there is no OPENAI_API_KEY

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            URL, files={"file": ("cv.pdf", PDF, "application/pdf")}, headers=upload.headers
        )

    assert response.status_code == 500 and response.json()["code"] == "llm_configuration_error"


# === no CV text in an error, an answer or a log =====================================


def test_nothing_of_the_cv_is_in_any_answer_or_log_when_things_go_wrong(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret_pdf = cv_pdf(extra_line=MARKER)
    scenarios: list[tuple[str, list[object], bytes]] = [
        (
            "a model that raises with the text in its message",
            [RuntimeError(f"boom {MARKER}")],
            secret_pdf,
        ),
        ("answers that break the schema, with the text in them", [BAD_ITEM] * 3, secret_pdf),
        ("a model that says it is not a CV", [NOT_A_CV], secret_pdf),
        ("a model that is down", [LLMUnavailableError("The AI model is unavailable.")], secret_pdf),
        (
            "a damaged PDF that holds the text",
            [],
            b"%PDF-1.4\n" + MARKER.encode() + b"\n" + b"\x00" * 300,
        ),
        ("a refused file that holds the text", [], MARKER.encode() * 20),
    ]
    for index, (label, script, data) in enumerate(scenarios):
        folder = tmp_path / f"s{index}"
        folder.mkdir()
        upload = make_upload_app(folder, monkeypatch, *script)
        with watch_logs() as log:
            response = send(upload, data)

        assert response.status_code >= 400, label
        assert MARKER not in response.text, f"{label}: in the answer"
        assert MARKER not in log.getvalue(), f"{label}: in the log"
        assert MARKER.encode() not in database_bytes(folder), f"{label}: in the database"


def test_the_log_of_a_failing_parse_holds_codes_and_counts_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch, RuntimeError(f"boom {MARKER}"))

    with watch_logs() as log:
        send(upload, cv_pdf(extra_line=MARKER))

    text = log.getvalue()
    assert "unhandled_exception type=RuntimeError" in text and "boom" not in text
    assert "Ayşe" not in text and "Yılmaz" not in text and "example.com" not in text


# === AC4: the cost is logged to the database, the CV is not =========================


def test_a_successful_parse_writes_one_usage_log_with_the_tokens_the_model_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)

    send(upload)

    [row] = usage_rows(tmp_path)
    assert row["operation"] == "cv_parse" and row["success"] == 1 and row["error_code"] is None
    assert str(row["user_id"]).replace("-", "") == upload.user_id.hex
    assert (row["input_tokens"], row["output_tokens"]) == (INPUT_TOKENS, OUTPUT_TOKENS)
    assert row["model"] == "fake-model" and isinstance(row["duration_ms"], int)


def test_every_answer_of_the_model_is_counted_including_the_ones_the_parser_sends_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch, EMPTY_CV, good_answer())

    response = send(upload)

    [row] = usage_rows(tmp_path)
    assert response.status_code == 200 and len(upload.llm.calls) == 2
    assert (row["input_tokens"], row["output_tokens"]) == (2 * INPUT_TOKENS, 2 * OUTPUT_TOKENS)


@pytest.mark.parametrize(
    ("script", "data", "code", "tokens"),
    [
        ([NOT_A_CV], PDF, "cv_not_a_cv", INPUT_TOKENS),
        ([LLMUnavailableError("The AI model is unavailable.")], PDF, "llm_unavailable", 0),
        ([RuntimeError("boom")], PDF, "internal_error", 0),
        ([], image_only_pdf(), "pdf_scanned", 0),
        ([], b"not a pdf at all", "pdf_unsupported_type", 0),
    ],
    ids=["not_a_cv", "model_unavailable", "bug", "scanned_pdf", "not_a_pdf"],
)
def test_a_parse_that_fails_is_logged_with_its_error_code_and_never_its_message(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    script: list[object],
    data: bytes,
    code: str,
    tokens: int,
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch, *script)

    send(upload, data)

    [row] = usage_rows(tmp_path)
    assert row["success"] == 0 and row["error_code"] == code and row["input_tokens"] == tokens


def test_what_is_refused_before_the_work_is_not_a_logged_operation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)

    send(upload, filename="cv.docx", content_type=WORD)
    send(upload, headers={})
    raw_post(upload, "application/json", b"{}")

    assert usage_rows(tmp_path) == []


def test_the_database_holds_the_cost_of_the_call_and_nothing_of_the_cv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)

    send(upload, cv_pdf(extra_line=MARKER), filename="Ayşe-Yılmaz-CV.pdf")

    stored = database_bytes(tmp_path)
    for secret in (
        MARKER,
        "Ayşe",
        "Yılmaz",
        "ayse.yilmaz@example.com",
        "+90 532",
        "Yazılım",
        "Ayşe-Yılmaz-CV",
    ):
        assert secret.encode() not in stored, secret
    with sqlite3.connect(tmp_path / "app.db") as connection:
        tables = [
            r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        ]
        everything = " ".join(
            str(value)
            for table in tables
            for row in connection.execute(f"SELECT * FROM {table}")
            for value in row
        )
    assert MARKER not in everything and "Yılmaz" not in everything


def test_the_usage_of_the_signed_in_account_shows_what_the_parse_cost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch, good_answer(), good_answer())
    with TestClient(upload.app) as client:
        client.post(URL, files={"file": ("cv.pdf", PDF, "application/pdf")}, headers=upload.headers)
        client.post(URL, files={"file": ("cv.pdf", PDF, "application/pdf")}, headers=upload.headers)
        summary = client.get("/api/v1/usage/me", headers=upload.headers).json()

    assert summary["tokens_used"] == 2 * (INPUT_TOKENS + OUTPUT_TOKENS)
    assert summary["input_tokens"] == 2 * INPUT_TOKENS


def test_a_usage_log_that_cannot_be_written_neither_fails_the_parse_nor_hides_its_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.exceptions import DatabaseOperationError
    from app.db.repositories import UsageLogRepository

    async def broken(self, data):  # type: ignore[no-untyped-def]
        raise DatabaseOperationError("The database operation failed (create)")

    upload = make_upload_app(tmp_path, monkeypatch, good_answer(), NOT_A_CV)
    monkeypatch.setattr(UsageLogRepository, "create", broken)

    with watch_logs() as log, TestClient(upload.app, raise_server_exceptions=False) as client:
        worked = client.post(
            URL, files={"file": ("cv.pdf", PDF, "application/pdf")}, headers=upload.headers
        )
        failed = client.post(
            URL, files={"file": ("cv.pdf", PDF, "application/pdf")}, headers=upload.headers
        )

    assert worked.status_code == 200  # the result was paid for: it is not thrown away
    assert (failed.status_code, failed.json()["code"]) == (
        422,
        "cv_not_a_cv",
    )  # the real error stays
    assert (
        log.getvalue().count(
            "usage_record_failed operation=cv_parse error_type=DatabaseOperationError"
        )
        == 2
    )


# === the connection is not held while the model thinks ==============================


def test_no_database_transaction_is_open_while_the_model_is_called(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typing import Annotated

    from fastapi import Depends

    from app.api.dependencies import get_database, get_session
    from app.core.database import Database

    upload = make_upload_app(tmp_path, monkeypatch)
    seen: list[bool] = []
    sessions: list[object] = []

    async def spying_session(database: Annotated[Database, Depends(get_database)]):  # type: ignore[no-untyped-def]
        async with database.session() as session:
            sessions.append(session)
            yield session

    original = upload.llm.generate_structured

    async def inspecting(**kwargs):  # type: ignore[no-untyped-def]
        seen.append(sessions[0].in_transaction())  # type: ignore[attr-defined]
        return await original(**kwargs)

    upload.llm.generate_structured = inspecting  # type: ignore[method-assign]
    upload.app.dependency_overrides[get_session] = spying_session

    assert send(upload).status_code == 200
    assert seen == [False]  # the check of the token only read, and its connection went back


# === the documentation page =========================================================


def test_the_endpoint_is_in_the_documentation_with_its_file_field_security_and_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = make_upload_app(tmp_path, monkeypatch)

    with TestClient(upload.app) as client:
        page = client.get("/docs")
        schema = client.get("/openapi.json").json()

    operation = schema["paths"][URL]["post"]
    assert page.status_code == 200 and "swagger" in page.text.lower()
    assert operation["tags"] == ["cv"] and operation["summary"].startswith("Parse a CV")
    assert operation["security"] and operation["requestBody"]["required"] is True
    assert set(operation["responses"]) >= {"200", "400", "401", "413", "415", "422", "502", "503"}
    ok = operation["responses"]["200"]["content"]["application/json"]["schema"]
    assert ok == {"$ref": "#/components/schemas/CV"}
