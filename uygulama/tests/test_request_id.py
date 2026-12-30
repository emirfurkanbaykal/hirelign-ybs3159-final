"""Tests for the request id middleware."""

import re

import pytest
from fastapi.testclient import TestClient

from app.core.context import request_id_ctx


def test_request_id_is_generated_when_missing(client: TestClient) -> None:
    response = client.get("/health")

    assert re.fullmatch(r"[0-9a-f]{32}", response.headers["x-request-id"])


def test_two_requests_get_different_ids(client: TestClient) -> None:
    first = client.get("/health").headers["x-request-id"]
    second = client.get("/health").headers["x-request-id"]

    assert first != second


def test_valid_client_request_id_is_kept(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "frontend-req_12345"})

    assert response.headers["x-request-id"] == "frontend-req_12345"


@pytest.mark.parametrize(
    "bad", ["short", "x" * 65, "has space in it", "semi;colon;value", "ünicode-id-123"]
)
def test_invalid_client_request_id_is_replaced(client: TestClient, bad: str) -> None:
    raw_headers = [(b"X-Request-ID", bad.encode("latin-1"))]

    response = client.get("/health", headers=raw_headers)

    assert response.headers["x-request-id"] != bad
    assert re.fullmatch(r"[0-9a-f]{32}", response.headers["x-request-id"])


def test_request_id_is_available_to_code_during_the_request(error_client: TestClient) -> None:
    response = error_client.get("/__test__/request-id", headers={"X-Request-ID": "ctx-check-0001"})

    assert response.json() == {"request_id": "ctx-check-0001"}


def test_request_id_context_is_reset_after_the_request(client: TestClient) -> None:
    client.get("/health", headers={"X-Request-ID": "ctx-check-0002"})

    assert request_id_ctx.get() is None


def test_error_responses_carry_the_client_request_id(error_client: TestClient) -> None:
    response = error_client.get("/__test__/boom", headers={"X-Request-ID": "trace-me-000001"})

    assert response.headers["x-request-id"] == "trace-me-000001"
    assert response.json()["request_id"] == "trace-me-000001"
