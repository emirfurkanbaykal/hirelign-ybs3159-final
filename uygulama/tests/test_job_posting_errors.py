"""Tests for the job posting parsing errors and how the global handlers answer them."""

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.core.exceptions import BaseAppException, ParsingError
from app.core.job_posting import (
    JobPostingExtractionFailedError,
    JobPostingNoRequirementsError,
    JobPostingNotAJobPostingError,
    JobPostingParseError,
    JobPostingTextTooLongError,
    JobPostingTextTooShortError,
)

EXPECTED: list[tuple[type[JobPostingParseError], str, int]] = [
    (JobPostingTextTooShortError, "job_posting_text_too_short", 422),
    (JobPostingTextTooLongError, "job_posting_text_too_long", 413),
    (JobPostingNotAJobPostingError, "job_posting_not_a_job_posting", 422),
    (JobPostingNoRequirementsError, "job_posting_no_requirements", 422),
    (JobPostingExtractionFailedError, "job_posting_extraction_failed", 502),
]


def test_base_error_has_its_own_code_and_extends_the_hierarchy() -> None:
    error = JobPostingParseError("safe message")

    assert (error.code, error.http_status, error.message) == (
        "job_posting_parse_error",
        422,
        "safe message",
    )
    assert isinstance(error, ParsingError)
    assert isinstance(error, BaseAppException)


@pytest.mark.parametrize(("error_cls", "code", "status"), EXPECTED)
def test_specific_errors_have_stable_codes_and_are_job_posting_parse_errors(
    error_cls: type[JobPostingParseError], code: str, status: int
) -> None:
    error = error_cls("safe message")

    assert (error.code, error.http_status) == (code, status)
    assert isinstance(error, JobPostingParseError)


def test_every_error_has_a_code_of_its_own() -> None:
    codes = [code for _, code, _ in EXPECTED]

    assert len(set(codes)) == len(codes)
    assert all(code.startswith("job_posting_") for code in codes)


@pytest.fixture
def job_posting_error_client(app: FastAPI) -> TestClient:
    router = APIRouter(prefix="/__test__/job_posting")
    by_code = {code: error_cls for error_cls, code, _ in EXPECTED}

    @router.get("/{code}")
    def raise_error(code: str) -> None:
        raise by_code[code]("safe message")

    app.include_router(router)
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize(("error_cls", "code", "status"), EXPECTED)
def test_global_handler_answers_with_the_standard_json_body(
    job_posting_error_client: TestClient,
    error_cls: type[JobPostingParseError],
    code: str,
    status: int,
) -> None:
    response = job_posting_error_client.get(f"/__test__/job_posting/{code}")
    body = response.json()

    assert response.status_code == status
    assert (body["code"], body["error"]) == (code, "safe message")
    assert body["request_id"] == response.headers["x-request-id"]
