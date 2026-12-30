"""The scoring errors as the API answers them."""

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.core.scoring import NoScorableRequirementsError, ScoringError

EXPECTED: list[tuple[type[ScoringError], str]] = [
    (ScoringError, "scoring_error"),
    (NoScorableRequirementsError, "scoring_no_requirements"),
]


@pytest.fixture
def scoring_error_client(app: FastAPI) -> TestClient:
    router = APIRouter(prefix="/__test__/scoring")
    by_code = {code: error_cls for error_cls, code in EXPECTED}

    @router.get("/{code}")
    def raise_error(code: str) -> None:
        raise by_code[code]("safe message")

    app.include_router(router)
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize(("error_cls", "code"), EXPECTED)
def test_the_global_handler_answers_with_the_standard_json_body(
    scoring_error_client: TestClient, error_cls: type[ScoringError], code: str
) -> None:
    response = scoring_error_client.get(f"/__test__/scoring/{code}")
    body = response.json()

    assert response.status_code == 422
    assert (body["code"], body["error"]) == (code, "safe message")
    assert body["request_id"] == response.headers["x-request-id"]
