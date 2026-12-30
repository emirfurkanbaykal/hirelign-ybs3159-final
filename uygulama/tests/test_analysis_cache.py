"""F2 (kırmızı iskelet): the same posting twice costs one model call (M3)."""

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
from tests.match_helpers import GOOD_JOB_TEXT


def respaced(text: str) -> str:
    """The same posting, pasted with other spaces and line ends."""
    return "  ".join(text.split(" ")).replace("\n", " \n\n ")


def test_same_input_same_output_without_model_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        first = client.post(ANALYZE_MINE, json=mine_body(GOOD_JOB_TEXT), headers=match.headers)
        asked = model_calls(match)
        second = client.post(
            ANALYZE_MINE, json=mine_body(respaced(GOOD_JOB_TEXT)), headers=match.headers
        )

    assert first.status_code == 200 and second.status_code == 200, (first.text, second.text)
    assert model_calls(match) == asked  # the second one asked no model
    assert first.json()["cache_hit"] is False and second.json()["cache_hit"] is True
    assert first.json() | {"cache_hit": True} == second.json()
