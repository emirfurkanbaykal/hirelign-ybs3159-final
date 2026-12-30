"""F2 (kırmızı iskelet): the limits are checked before any model is asked."""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.evidence_helpers import (
    ANALYZE_MINE,
    make_bank,
    make_evidence_app,
    mine_body,
    model_calls,
)


def test_quota_exceeded_refused_before_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        with sqlite3.connect(tmp_path / "app.db") as connection:  # the month's quota is used up
            connection.execute("UPDATE users SET monthly_token_quota = 0")
        asked = model_calls(match)

        response = client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers)

    assert response.status_code == 429
    assert response.json()["code"] == "quota_exceeded"
    assert model_calls(match) == asked  # not a single call
