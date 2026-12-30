"""K-K3-4 = A (E133): the job search, "search now" and taking a posting off a list.

The first two call a model, so they get the quota and the one flight per person of every other
model endpoint. The address of a posting is never in a request line (the access log keeps those).
"""

import asyncio
import json
import sqlite3
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.services.jobs.http import HttpResponse
from tests.match_helpers import cv_json
from tests.test_jobs import SEARCH, FakeHttp, job, job_app, listed
from tests.test_jobs_page import JOBS, card
from tests.test_vault import MAIL, vault_app

RUN = "/api/v1/vault/alert/run"


class SlowHttp(FakeHttp):
    """Slow enough that requests sent together really overlap."""

    async def request(self, method: str, url: str, **options: Any) -> HttpResponse:
        await asyncio.sleep(0.2)
        return await super().request(method, url, **options)


def costing_answers() -> Mapping[str, HttpResponse | Exception]:
    """The same listings, and the provider says what the search used (no listing is analysed)."""
    found = json.loads(listed(job(1), job(2)).body)
    found["usage"] = {"input_tokens": 700, "output_tokens": 300}
    return {**answers(), "openai.com": HttpResponse(200, json.dumps(found).encode())}


def answers() -> Mapping[str, HttpResponse | Exception]:
    return {"openai.com": listed(job(1), job(2)), "jobs.example.com": HttpResponse(200, b"")}


def set_quota(folder: Path, extra: int) -> None:
    """Leave ``extra`` tokens of this month's quota."""
    with sqlite3.connect(folder / "app.db") as connection:
        used = connection.execute(
            "SELECT COALESCE(SUM(input_tokens + output_tokens), 0) FROM usage_logs"
        ).fetchone()[0]
        connection.execute("UPDATE users SET monthly_token_quota = ?", (used + extra,))


def test_a_used_up_quota_refuses_the_job_search_before_anything_is_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    http = FakeHttp(answers())
    match = job_app(tmp_path, monkeypatch, http)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        set_quota(tmp_path, 0)
        refused = client.post(SEARCH, json={"cv": cv_json()}, headers=match.headers)

    assert refused.status_code == 429 and refused.json()["code"] == "quota_exceeded"
    assert http.requests == []


def test_a_used_up_quota_refuses_search_now_and_does_not_spend_a_press(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    http = FakeHttp(answers())
    match = vault_app(tmp_path, monkeypatch, http)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        h = match.headers
        client.put("/api/v1/vault/cv", json=cv_json(), headers=h)
        before = client.put("/api/v1/vault/alert", json=MAIL, headers=h).json()["manual_left"]
        set_quota(tmp_path, 0)
        refused = client.post(RUN, headers=h)
        after = client.get("/api/v1/vault/alert", headers=h).json()["manual_left"]

    assert refused.status_code == 429 and refused.json()["code"] == "quota_exceeded"
    assert http.requests == [] and after == before == 3


def test_searches_sent_together_cannot_overrun_the_quota(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = job_app(tmp_path, monkeypatch, SlowHttp(costing_answers()))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        set_quota(tmp_path, 1)

        def ask(_: int) -> int:
            body = {"cv": cv_json()}
            return int(client.post(SEARCH, json=body, headers=match.headers).status_code)

        with ThreadPoolExecutor(3) as pool:
            codes = sorted(pool.map(ask, range(3)))

    assert codes == [200, 429, 429]


def test_search_now_pressed_together_cannot_pass_the_days_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, SlowHttp(answers()))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        h = match.headers
        client.put("/api/v1/vault/cv", json=cv_json(), headers=h)
        client.put("/api/v1/vault/alert", json=MAIL, headers=h)
        with ThreadPoolExecutor(5) as pool:
            sent = list(pool.map(lambda _: client.post(RUN, headers=h), range(5)))

    assert sorted(answer.status_code for answer in sent) == [200, 200, 200, 429, 429]
    refused = {answer.json()["code"] for answer in sent if answer.status_code == 429}
    assert refused == {"alert_limit_reached"}


def test_a_posting_cannot_be_taken_off_by_its_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        h = match.headers
        client.put(JOBS, headers=h, json=card(1, "liked"))
        gone = client.delete(JOBS, headers=h, params={"url": card(1, "liked")["url"]})
        left = client.get(JOBS, headers=h).json()["jobs"]
        parameters = client.get("/openapi.json").json()["paths"][JOBS]

    assert gone.status_code == 405 and len(left) == 1
    assert "delete" not in parameters
