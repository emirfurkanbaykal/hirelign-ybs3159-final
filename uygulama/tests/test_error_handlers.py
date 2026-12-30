"""Tests for the global exception handlers and the standard JSON error body."""

import re

import pytest
from fastapi.testclient import TestClient

from tests.conftest import SECRET_TEXT


def _assert_standard_body(body: dict[str, object]) -> None:
    assert isinstance(body["error"], str)
    assert isinstance(body["code"], str)
    assert set(body) <= {"error", "code", "request_id", "details"}


@pytest.mark.parametrize(
    ("path", "status", "code", "message"),
    [
        ("/__test__/parsing-error", 422, "parsing_error", "Could not parse the CV"),
        ("/__test__/validation-error", 422, "validation_error", "Data violates a rule"),
        ("/__test__/llm-error", 503, "llm_unavailable", "LLM provider unavailable"),
        ("/__test__/custom-error", 418, "custom_code", "Teapot"),
    ],
)
def test_domain_errors_return_standard_json(
    error_client: TestClient, path: str, status: int, code: str, message: str
) -> None:
    response = error_client.get(path)
    body = response.json()

    assert response.status_code == status
    assert response.headers["content-type"] == "application/json"
    _assert_standard_body(body)
    assert body["code"] == code
    assert body["error"] == message
    assert body["request_id"] == response.headers["x-request-id"]


def test_unhandled_exception_returns_generic_500(error_client: TestClient) -> None:
    response = error_client.get("/__test__/boom")
    body = response.json()

    assert response.status_code == 500
    _assert_standard_body(body)
    assert body["error"] == "Internal server error"
    assert body["code"] == "internal_server_error"
    assert body["request_id"] == response.headers["x-request-id"]


def test_unhandled_exception_leaks_no_internal_details(error_client: TestClient) -> None:
    response = error_client.get("/__test__/boom")
    text = response.text

    assert "SECRET-CV-TEXT" not in text
    assert "RuntimeError" not in text
    assert "Traceback" not in text
    assert "conftest" not in text
    assert ".py" not in text


def test_http_exception_uses_standard_body_without_echoing_detail(
    error_client: TestClient,
) -> None:
    response = error_client.get("/__test__/http-error")
    body = response.json()

    assert response.status_code == 403
    _assert_standard_body(body)
    assert (body["error"], body["code"]) == ("Forbidden", "http_403")
    assert "SECRET-CV-TEXT" not in response.text


def test_unknown_route_returns_standard_404(client: TestClient) -> None:
    response = client.get("/does-not-exist")

    assert response.status_code == 404
    _assert_standard_body(response.json())
    assert response.json()["code"] == "http_404"


def test_wrong_method_returns_standard_405_and_keeps_allow_header(client: TestClient) -> None:
    response = client.post("/health")

    assert response.status_code == 405
    assert response.json()["code"] == "http_405"
    assert "GET" in response.headers["allow"]


def test_request_validation_error_lists_fields_but_never_submitted_values(
    error_client: TestClient,
) -> None:
    response = error_client.post("/__test__/typed", json={"email": SECRET_TEXT, "age": SECRET_TEXT})
    body = response.json()

    assert response.status_code == 422
    _assert_standard_body(body)
    assert body["code"] == "request_validation_error"
    assert {item["field"] for item in body["details"]} == {"body.age"}
    assert all(set(item) == {"field", "reason"} for item in body["details"])
    assert "SECRET-CV-TEXT" not in response.text
    assert "ayse.yilmaz@example.com" not in response.text


def test_missing_field_is_reported_by_path(error_client: TestClient) -> None:
    response = error_client.post("/__test__/typed", json={"age": 3})

    assert response.status_code == 422
    assert [item["field"] for item in response.json()["details"]] == ["body.email"]


def test_health_still_works_and_has_request_id(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert re.fullmatch(r"[0-9a-f]{32}", response.headers["x-request-id"])
