"""``POST /api/v1/match/optimize-saved``: a tailored CV from a saved posting (G2, G3)."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.evidence_helpers import (
    ANALYZE_MINE,
    can_cv,
    make_bank,
    make_evidence_app,
    mine_body,
    model_calls,
)
from tests.job_samples import posting_answer
from tests.match_helpers import GOOD_JOB_TEXT, MatchApp

OPTIMIZE_SAVED = "/api/v1/match/optimize-saved"
JOBS = "/api/v1/vault/jobs"
LINK = "https://jobs.example.com/ilan/1"


def saved(client: TestClient, match: MatchApp, *, posting: Any) -> str:
    body = {"url": LINK, "title": "Analist", "status": "liked", "posting": posting}
    answer = client.put(JOBS, json=body, headers=match.headers)
    assert answer.status_code == 200, answer.text
    return str(answer.json()["jobs"][0]["id"])


def test_a_low_score_still_gives_a_cv_without_the_missing_skills(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = ["Kubernetes", "Terraform", "Go", "Rust"]
    job = posting_answer(title="Platform Engineer", mandatory=missing, preferred=[])
    match = make_evidence_app(tmp_path, monkeypatch, job=job)
    text = f"{GOOD_JOB_TEXT}\nRequirements\n- Kubernetes\n- Terraform\n- Go\n- Rust"
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        mine = client.post(ANALYZE_MINE, json=mine_body(text), headers=match.headers)
        assert mine.status_code == 200, mine.text
        job_id = saved(client, match, posting=mine.json()["posting"])
        one = client.get(f"{JOBS}/{job_id}", headers=match.headers)
        listed = client.get(JOBS, headers=match.headers)
        answer = client.post(
            OPTIMIZE_SAVED, json={"job_id": job_id, "language": "en"}, headers=match.headers
        )

    assert mine.json()["score"] < 65
    assert one.json()["posting"] == mine.json()["posting"]
    item = listed.json()["jobs"][0]
    assert item["has_posting"] is True and "posting" not in item
    assert answer.status_code == 200, answer.text
    out = answer.json()["outcome"]["cv"]
    shown = str(out).casefold()
    for name in ("kubernetes", "terraform", "rust"):
        assert name not in shown, name
    before = can_cv().model_dump(mode="json")
    assert [w["company"] for w in out["work_experience"]] == [
        w["company"] for w in before["work_experience"]
    ]
    assert out["contact"] == before["contact"]


def test_the_refusals_ask_no_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    posting = {"job_title": "Analist", "mandatory_skills": ["Python"]}
    with TestClient(match.app, raise_server_exceptions=False) as client:

        def ask(job_id: str) -> tuple[int, str]:
            answer = client.post(OPTIMIZE_SAVED, json={"job_id": job_id}, headers=match.headers)
            return answer.status_code, answer.json()["code"]

        unknown = ask("f" * 16)
        job_id = saved(client, match, posting=None)
        no_cv = ask(job_id)
        make_bank(client, match)
        no_posting = ask(job_id)
        kept = saved(client, match, posting=posting)
        anonymous = client.post(OPTIMIZE_SAVED, json={"job_id": kept}).status_code
        calls = model_calls(match)

    assert unknown[0] == 404
    assert no_cv[0] in (404, 409)
    assert no_posting == (409, "posting_missing")
    assert anonymous == 401 and calls == 0


def test_marking_a_job_again_keeps_its_posting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    posting = {"job_title": "Analist", "mandatory_skills": ["Python"], "not_counted": ["Excel"]}
    with TestClient(match.app, raise_server_exceptions=False) as client:
        job_id = saved(client, match, posting=posting)
        body = {"url": LINK, "title": "Analist", "status": "applied"}
        client.put(JOBS, json=body, headers=match.headers)
        one = client.get(f"{JOBS}/{job_id}", headers=match.headers).json()
        gone = client.get(f"{JOBS}/{'f' * 16}", headers=match.headers)

    assert one["status"] == "applied" and one["posting"]["mandatory_skills"] == ["Python"]
    assert one["posting"]["not_counted"] == []  # another person's page text is not kept
    assert (gone.status_code, gone.json()["code"]) == (404, "saved_job_not_found")
