"""F2-AC-43 (C-9): the endpoints that call a model refuse an used-up quota before any model call."""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.evidence_helpers import make_evidence_app, model_calls

CALLS: list[tuple[str, dict[str, object]]] = [
    ("/api/v1/match/analyze", {}),
    ("/api/v1/match/optimize", {}),
    ("/api/v1/cv/parse", {}),
    ("/api/v1/interview/more", {}),
    ("/api/v1/interview/feedback", {}),
    ("/api/v1/match/optimize-saved", {}),
]


@pytest.mark.parametrize(("path", "body"), CALLS)
def test_used_up_quota_is_refused_before_the_model(
    path: str, body: dict[str, object], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        with sqlite3.connect(tmp_path / "app.db") as connection:
            connection.execute("UPDATE users SET monthly_token_quota = 0")
        response = client.post(path, json=body, headers=match.headers)
    assert response.status_code == 429, response.text
    assert response.json()["code"] == "quota_exceeded"
    assert "retry-after" not in response.headers
    assert model_calls(match) == 0
