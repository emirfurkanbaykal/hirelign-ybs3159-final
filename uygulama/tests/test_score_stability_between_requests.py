"""The same CV and posting have one score, whichever request works it out.

The judge model answers differently every time it is asked. What it decided when the person
analyzed a posting is kept (sealed) with the posting they save, for exactly that CV, posting,
model and prompts, so the tailoring starts from the score the person saw.
"""

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.schemas.cv import CV
from app.schemas.requirement_judgment import RequirementVerdictBatch
from tests.evidence_helpers import (
    ANALYZE_MINE,
    can_cv,
    can_payload,
    make_bank,
    make_evidence_app,
    mine_body,
)
from tests.job_samples import posting_answer
from tests.match_helpers import GOOD_JOB_TEXT, MatchApp

OPTIMIZE_SAVED = "/api/v1/match/optimize-saved"
OPTIMIZE = "/api/v1/match/optimize"
JOBS = "/api/v1/vault/jobs"
EXPORT = "/api/v1/users/me/export"
LINK = "https://jobs.example.com/ilan/1"
BROAD = "Table wrangling"
MET = {"verdicts": [{"requirement": BROAD, "skill": "Pandas"}]}
NONE: dict[str, Any] = {"verdicts": []}


def changing_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *answers: dict[str, Any]
) -> MatchApp:
    """The judge gives ``answers`` one after the other (the last one is repeated)."""
    job = posting_answer(title="Analyst", mandatory=["Python", BROAD], preferred=[])
    match = make_evidence_app(tmp_path, monkeypatch, job=job)
    match.llm._answers[RequirementVerdictBatch] = list(answers)
    return match


def analyze(client: TestClient, match: MatchApp, **changes: Any) -> dict[str, Any]:
    text = f"{GOOD_JOB_TEXT}\nRequirements\n- Python\n- {BROAD}"
    answer = client.post(ANALYZE_MINE, json=mine_body(text, **changes), headers=match.headers)
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def save(client: TestClient, match: MatchApp, posting: Any = None, **changes: Any) -> str:
    body = {"url": LINK, "title": "Analyst", "posting": posting} | changes
    answer = client.put(JOBS, json=body, headers=match.headers)
    assert answer.status_code == 200, answer.text
    assert "decisions" not in answer.text
    return str(answer.json()["jobs"][0]["id"])


def restart(match: MatchApp) -> None:
    """What a restart of the engine does to the memories of the process."""
    for name in ("analysis_cache", "posting_cache"):
        cache = getattr(match.app.state, name, None)
        if cache is not None:
            cache.clear()


def baseline(client: TestClient, match: MatchApp, job_id: str, language: str = "en") -> int:
    answer = client.post(
        OPTIMIZE_SAVED, json={"job_id": job_id, "language": language}, headers=match.headers
    )
    assert answer.status_code == 200, answer.text
    assert "decisions" not in answer.text
    return int(answer.json()["outcome"]["baseline"]["score"])


def judged(match: MatchApp) -> int:
    return match.llm.calls.count("RequirementVerdictBatch")


@pytest.mark.parametrize("restarted", [False, True])
@pytest.mark.parametrize(("first", "later"), [(MET, NONE), (NONE, MET)])
def test_tailoring_starts_from_the_score_of_the_analysis(
    first: dict[str, Any],
    later: dict[str, Any],
    restarted: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    match = changing_app(tmp_path, monkeypatch, first, later)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        mine = analyze(client, match)
        job_id = save(client, match, mine["posting"])
        if restarted:
            restart(match)
        scores = [baseline(client, match, job_id) for _ in range(2)]

    assert scores == [mine["score"]] * 2


def test_the_decisions_survive_a_label_change_and_another_language(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = changing_app(tmp_path, monkeypatch, MET, NONE)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        mine = analyze(client, match, language="tr")
        job_id = save(client, match, mine["posting"])
        restart(match)
        save(client, match, status="applied")
        assert baseline(client, match, job_id, "en") == mine["score"]


def test_a_changed_cv_is_judged_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    match = changing_app(tmp_path, monkeypatch, MET, NONE)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        mine = analyze(client, match)
        job_id = save(client, match, mine["posting"])
        payload = can_payload()
        payload["skills"]["technical_skills"].append("Looker")
        make_bank(client, match, CV.model_validate(payload))
        before = judged(match)
        changed = baseline(client, match, job_id)

    assert judged(match) > before and changed < mine["score"]


def test_another_model_is_asked_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api.dependencies import get_app_settings

    match = changing_app(tmp_path, monkeypatch, MET, NONE)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        mine = analyze(client, match)
        job_id = save(client, match, mine["posting"])
        other = match.settings.model_copy(update={"llm_model": "another-model"})
        match.app.dependency_overrides[get_app_settings] = lambda: other
        assert baseline(client, match, job_id) < mine["score"]


def test_a_changed_posting_does_not_reuse_the_decisions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = changing_app(tmp_path, monkeypatch, MET, NONE)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        mine = analyze(client, match)
        save(client, match, mine["posting"])
        posting = mine["posting"] | {"mandatory_skills": ["Python", BROAD, "SQL"]}
        job_id = save(client, match, posting)
        before = judged(match)
        baseline(client, match, job_id)

    assert judged(match) > before


def test_a_job_saved_without_decisions_still_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = changing_app(tmp_path, monkeypatch, NONE)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        job_id = save(client, match, {"job_title": "Analyst", "mandatory_skills": ["Python"]})
        assert baseline(client, match, job_id) == 100


def test_a_pasted_posting_is_tailored_from_the_score_of_its_analysis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = changing_app(tmp_path, monkeypatch, MET, NONE)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        mine = analyze(client, match)
        body = {
            "cv": can_cv().model_dump(mode="json"),
            "job": mine["posting"],
            "language": "en",
        }
        answer = client.post(OPTIMIZE, json=body, headers=match.headers)

    assert answer.status_code == 200, answer.text
    assert answer.json()["outcome"]["baseline"]["score"] == mine["score"]


def test_the_decisions_are_sealed_exported_never_shown_and_go_with_the_cv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    match = changing_app(tmp_path, monkeypatch, MET, NONE)
    with TestClient(match.app, raise_server_exceptions=False) as client, caplog.at_level("DEBUG"):
        make_bank(client, match)
        job_id = save(client, match, analyze(client, match)["posting"])
        one = client.get(f"{JOBS}/{job_id}", headers=match.headers)
        listed = client.get(JOBS, headers=match.headers)
        copy = client.get(EXPORT, headers=match.headers).json()
        with sqlite3.connect(tmp_path / "app.db") as connection:
            dump = "\n".join(connection.iterdump())
        gone = client.delete("/api/v1/users/me/saved-cv", headers=match.headers)
        after = client.get(EXPORT, headers=match.headers).json()

    assert one.status_code == 200 and "decisions" not in one.json()
    assert "decisions" not in listed.text
    assert "pandas" in json.dumps(copy["saved_jobs"][0]["decisions"])
    assert "pandas" not in dump.casefold() and BROAD.casefold() not in dump.casefold()
    assert "pandas" not in caplog.text.casefold()
    assert gone.status_code == 204 and after["saved_cv"] is None
    [job] = after["saved_jobs"]
    assert job["posting"]["mandatory_skills"] == ["Python", BROAD] and job["decisions"] is None
