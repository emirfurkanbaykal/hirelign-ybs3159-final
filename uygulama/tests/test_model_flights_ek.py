"""F3-AC-19, the other two model endpoints: optimize and cv/parse (one flight each)."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.cv_upload_helpers import URL as PARSE
from tests.cv_upload_helpers import cv_pdf
from tests.evidence_helpers import make_evidence_app
from tests.match_helpers import ANALYZE, COMPANY, OPTIMIZE, analyze_body, cv_json, make_match_app
from tests.test_model_flights import _room_for_one_request


def test_f3_ac19_concurrent_optimize_requests_cannot_overrun_the_quota(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, delay=0.3)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        first = client.post(ANALYZE, json=analyze_body(), headers=match.headers)
        assert first.status_code == 200, first.text
        job = first.json()["job"]
        _room_for_one_request(tmp_path / "app.db")
        body = {"cv": cv_json(), "job": job, "company_name": COMPANY}

        def ask(_: int) -> int:
            return int(client.post(OPTIMIZE, json=body, headers=match.headers).status_code)

        with ThreadPoolExecutor(3) as pool:
            codes = sorted(pool.map(ask, range(3)))

    assert codes == [200, 429, 429]


def test_f3_ac19_concurrent_cv_parse_requests_cannot_overrun_the_quota(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    match.llm._delay = 0.3
    with TestClient(match.app, raise_server_exceptions=False) as client:
        _room_for_one_request(tmp_path / "app.db")

        def ask(_: int) -> int:
            files = {"file": ("cv.pdf", cv_pdf(), "application/pdf")}
            return int(client.post(PARSE, files=files, headers=match.headers).status_code)

        with ThreadPoolExecutor(3) as pool:
            codes = sorted(pool.map(ask, range(3)))

    assert codes == [200, 429, 429]
