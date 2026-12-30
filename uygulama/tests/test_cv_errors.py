"""Tests for the CV parsing errors and how the global handlers answer them."""

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.core.cv import (
    CVCorrectionError,
    CVExtractionFailedError,
    CVNotACVError,
    CVParseError,
    CVTextTooLongError,
    CVTextTooShortError,
)
from app.core.exceptions import BaseAppException, ParsingError, ValidationAppError

EXPECTED: list[tuple[type[CVParseError], str, int]] = [
    (CVTextTooShortError, "cv_text_too_short", 422),
    (CVTextTooLongError, "cv_text_too_long", 413),
    (CVNotACVError, "cv_not_a_cv", 422),
    (CVExtractionFailedError, "cv_extraction_failed", 502),
]


def test_base_error_has_its_own_code_and_extends_the_hierarchy() -> None:
    error = CVParseError("safe message")

    assert (error.code, error.http_status, error.message) == ("cv_parse_error", 422, "safe message")
    assert isinstance(error, ParsingError)
    assert isinstance(error, BaseAppException)


@pytest.mark.parametrize(("error_cls", "code", "status"), EXPECTED)
def test_specific_errors_have_stable_codes_and_are_cv_parse_errors(
    error_cls: type[CVParseError], code: str, status: int
) -> None:
    error = error_cls("safe message")

    assert (error.code, error.http_status) == (code, status)
    assert isinstance(error, CVParseError)


@pytest.fixture
def cv_error_client(app: FastAPI) -> TestClient:
    router = APIRouter(prefix="/__test__/cv")
    by_code = {code: error_cls for error_cls, code, _ in EXPECTED}

    @router.get("/{code}")
    def raise_cv_error(code: str) -> None:
        raise by_code[code]("safe message")

    app.include_router(router)
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize(("error_cls", "code", "status"), EXPECTED)
def test_global_handler_answers_with_the_standard_json_body(
    cv_error_client: TestClient, error_cls: type[CVParseError], code: str, status: int
) -> None:
    response = cv_error_client.get(f"/__test__/cv/{code}")
    body = response.json()

    assert response.status_code == status
    assert (body["code"], body["error"]) == (code, "safe message")
    assert body["request_id"] == response.headers["x-request-id"]


# --- corrections (S1-4) --------------------------------------------------------------


def test_correction_error_is_a_validation_app_error_with_path_details() -> None:
    error = CVCorrectionError(
        "Operation 2 (remove) at /work_experience/9: index out of range.",
        code="cv_correction_index_out_of_range",
        path="/work_experience/9",
        operation_index=2,
        issues=(("/work_experience/9", "index out of range"),),
    )

    assert isinstance(error, ValidationAppError)
    assert isinstance(error, BaseAppException)
    assert not isinstance(error, ParsingError)  # it is about the user's data, not about parsing
    assert (error.code, error.http_status) == ("cv_correction_index_out_of_range", 422)
    assert (error.path, error.operation_index) == ("/work_experience/9", 2)
    assert error.issues == (("/work_experience/9", "index out of range"),)


def test_correction_error_has_a_default_code_and_optional_details() -> None:
    error = CVCorrectionError("something")

    assert (error.code, error.http_status) == ("cv_correction_error", 422)
    assert (error.path, error.operation_index, error.issues) == (None, None, ())


@pytest.fixture
def correction_client(app: FastAPI) -> TestClient:
    """A route that applies a (bad) correction and lets the global handler answer."""
    from app.schemas.cv import CV
    from app.services.cv import CVCorrectionService

    router = APIRouter(prefix="/__test__")

    @router.get("/correction-error")
    def bad_correction() -> None:
        CVCorrectionService().apply(CV(), [{"op": "remove", "path": "/education/3"}])

    app.include_router(router)
    return TestClient(app, raise_server_exceptions=False)


def test_global_handler_answers_a_failed_correction_with_the_path_in_the_message(
    correction_client: TestClient,
) -> None:
    response = correction_client.get("/__test__/correction-error")
    body = response.json()

    assert response.status_code == 422
    assert body["code"] == "cv_correction_index_out_of_range"
    assert "/education/3" in body["error"]
    assert body["request_id"] == response.headers["x-request-id"]
