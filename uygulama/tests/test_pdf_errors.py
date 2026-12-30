"""Tests for the PDF domain errors and how the global handlers answer them."""

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.core.exceptions import BaseAppException, ParsingError
from app.core.pdf import (
    PdfCorruptError,
    PdfEncryptedError,
    PdfError,
    PdfScannedError,
    PdfTooLargeError,
    PdfTooManyPagesError,
    PdfUnsupportedTypeError,
)

EXPECTED: list[tuple[type[PdfError], str, int]] = [
    (PdfUnsupportedTypeError, "pdf_unsupported_type", 415),
    (PdfTooLargeError, "pdf_too_large", 413),
    (PdfTooManyPagesError, "pdf_too_many_pages", 413),
    (PdfEncryptedError, "pdf_encrypted", 422),
    (PdfCorruptError, "pdf_corrupt", 422),
    (PdfScannedError, "pdf_scanned", 422),
]


@pytest.mark.parametrize(("error_cls", "code", "status"), EXPECTED)
def test_pdf_errors_have_stable_code_and_status(
    error_cls: type[PdfError], code: str, status: int
) -> None:
    error = error_cls("safe message")

    assert (error.code, error.http_status, error.message) == (code, status, "safe message")


@pytest.mark.parametrize(("error_cls", "_code", "_status"), EXPECTED)
def test_pdf_errors_extend_the_s0_3_exception_base(
    error_cls: type[PdfError], _code: str, _status: int
) -> None:
    assert issubclass(error_cls, PdfError)
    assert issubclass(error_cls, ParsingError)
    assert issubclass(error_cls, BaseAppException)


@pytest.fixture
def pdf_error_client(app: FastAPI) -> TestClient:
    router = APIRouter(prefix="/__test__/pdf")
    by_code = {code: error_cls for error_cls, code, _ in EXPECTED}

    @router.get("/{code}")
    def raise_pdf_error(code: str) -> None:
        raise by_code[code]("safe message")

    app.include_router(router)
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize(("error_cls", "code", "status"), EXPECTED)
def test_global_handler_returns_standard_json_for_pdf_errors(
    pdf_error_client: TestClient, error_cls: type[PdfError], code: str, status: int
) -> None:
    response = pdf_error_client.get(f"/__test__/pdf/{code}")
    body = response.json()

    assert response.status_code == status
    assert body["code"] == code
    assert body["error"] == "safe message"
    assert body["request_id"] == response.headers["x-request-id"]
