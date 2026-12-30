"""Review issue #6: the jobs page. Filters for the search, and the lists the person keeps.

Liked, applied and hidden postings are sealed in the account like a saved CV: only the card (title,
company, place, score, link) is kept, never the posting's text. A hidden posting is not searched
for or scored again (each score costs an analysis).
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.schemas.vault import MAX_SAVED_JOBS
from tests.match_helpers import cv_json, make_match_app
from tests.test_jobs import SEARCH, FakeHttp, job, job_app, listed
from tests.test_vault import vault_app

JOBS = "/api/v1/vault/jobs"


def card(n: int, status: str, **changes: Any) -> dict[str, Any]:
    return {
        "url": f"https://jobs.example.com/{n}",
        "title": f"Backend Developer {n}",
        "company": f"Firma {n}",
        "place": "İstanbul",
        "score": 80,
        "color_code": "GREEN",
        "status": status,
    } | changes


def test_a_posting_is_liked_applied_to_and_taken_off_and_applied_keeps_its_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        h = match.headers
        empty = client.get(JOBS, headers=h).json()
        client.put(JOBS, headers=h, json=card(1, "liked"))
        client.put(JOBS, headers=h, json=card(2, "hidden"))
        applied = client.put(JOBS, headers=h, json=card(1, "applied")).json()
        liked_again = client.put(JOBS, headers=h, json=card(1, "liked")).json()
        hidden_id = next(j["id"] for j in liked_again["jobs"] if j["status"] == "hidden")
        off = client.delete(f"{JOBS}/{hidden_id}", headers=h).json()

    assert empty == {"jobs": [], "counts": {"liked": 0, "applied": 0, "hidden": 0}}
    first = applied["jobs"][0]
    assert first["status"] == "applied" and first["applied_at"] is not None
    assert applied["counts"] == {"liked": 0, "applied": 1, "hidden": 1}
    assert liked_again["jobs"][0]["applied_at"] == first["applied_at"]  # the date stays
    assert [job["url"] for job in off["jobs"]] == ["https://jobs.example.com/1"]


def test_only_the_card_is_kept_and_a_bad_link_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        h = match.headers
        extra = client.put(JOBS, headers=h, json=card(1, "liked", snippet="the whole posting"))
        plain = client.put(JOBS, headers=h, json=card(1, "liked", url="http://x.example.com/1"))
        unknown = client.put(JOBS, headers=h, json=card(1, "starred"))

    assert extra.status_code == plain.status_code == unknown.status_code == 422


def test_the_lists_are_capped_and_the_oldest_hidden_go_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        h = match.headers
        client.put(JOBS, headers=h, json=card(0, "applied"))
        for n in range(1, MAX_SAVED_JOBS + 2):
            last = client.put(JOBS, headers=h, json=card(n, "hidden"))

    body = last.json()
    assert len(body["jobs"]) == MAX_SAVED_JOBS
    assert body["counts"]["applied"] == 1  # an application is never pushed out by hidden ones
    assert "https://jobs.example.com/1" not in {job["url"] for job in body["jobs"]}


def test_the_lists_need_consent_and_go_with_the_account_and_into_the_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        h = match.headers
        client.put(JOBS, headers=h, json=card(1, "applied"))
        copy = client.get("/api/v1/users/me/export", headers=h).json()
        gone = client.delete("/api/v1/users/me/saved-jobs", headers=h)
        after = client.get(JOBS, headers=h).json()

    assert copy["saved_jobs"][0]["title"] == "Backend Developer 1"
    assert gone.status_code == 204 and after["jobs"] == []

    (tmp_path / "b").mkdir()
    no_consent = make_match_app(tmp_path / "b", monkeypatch, consent=False)
    with TestClient(no_consent.app) as client:
        refused = client.get(JOBS, headers=no_consent.headers)
    assert refused.status_code == 403


def test_a_hidden_posting_is_not_scored_again_and_the_filters_reach_the_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pydantic import SecretStr

    from app.api.dependencies import get_http_client
    from tests.test_vault import VAULT_KEY

    http = FakeHttp({"openai.com": listed(job(1), job(2)), "jobs.example.com": _ok()})
    match = job_app(tmp_path, monkeypatch, http, vault_key=SecretStr(VAULT_KEY))
    match.app.dependency_overrides[get_http_client] = lambda: http
    with TestClient(match.app, raise_server_exceptions=False) as client:
        client.put(JOBS, headers=match.headers, json=card(2, "hidden"))
        found = client.post(
            SEARCH,
            headers=match.headers,
            json={
                "cv": cv_json(),
                "work_mode": "remote",
                "level": "new_grad",
                "posted_within_days": 7,
            },
        )

    assert found.status_code == 200, found.text
    assert [item["url"] for item in found.json()["listings"]] == ["https://jobs.example.com/1"]
    asked = next(r for r in http.requests if "openai.com" in r["url"])["body"]
    assert "Only new graduate or entry-level positions." in asked["input"]
    assert "Only remote work." in asked["input"]
    assert "last 7 days" in asked["instructions"]


def _ok() -> Any:
    from app.services.jobs.http import HttpResponse

    return HttpResponse(200, b"")
