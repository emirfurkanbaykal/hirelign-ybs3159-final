"""The requirement types through the whole API (S8-2): languages scored, other items shown only."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.job_samples import posting_answer
from tests.match_helpers import (
    ANALYZE,
    GOOD_JOB_TEXT,
    analyze_body,
    cv_json,
    make_match_app,
    model_answers,
)

TEXT = GOOD_JOB_TEXT.replace(
    "\n\nNice to have",
    "\n- German at B2 level is required\n- A bachelor's degree is required\n"
    "- A portfolio is a plus\n\nNice to have",
    1,
)  # the added conditions sit in the requirements section (F3-AC-55: benefits are no source)

READING = posting_answer(
    title="Senior Backend Developer",
    mandatory=["Python", "FastAPI"],
    languages=[{"name": "German", "level": "B2", "required": True}],
    other=["Bachelor's degree", "Portfolio"],
    years=3,
)


def analyze(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **changes: object
) -> dict[str, object]:
    match = make_match_app(tmp_path, monkeypatch, model_answers(job=READING))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        answer = client.post(ANALYZE, json=analyze_body(TEXT, **changes), headers=match.headers)
    assert answer.status_code == 200, answer.text
    body: dict[str, object] = answer.json()
    return body


def test_a_missing_language_is_a_typed_gap_and_other_items_are_information(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = analyze(tmp_path, monkeypatch)

    scoring = body["scoring"]
    assert isinstance(scoring, dict)
    gaps = scoring["breakdown"]["gaps"]
    assert [(g["requirement"], g["type"]) for g in gaps] == [("German (B2)", "language")]
    assert scoring["breakdown"]["mandatory_total"] == 3  # two skills and the language
    job = body["job"]
    assert isinstance(job, dict)
    assert job["other_requirements"] == ["Bachelor's degree", "Portfolio"]
    assert "Bachelor's degree" not in str(scoring["missing_critical_skills"])


def test_the_language_is_met_when_the_cv_lists_it_at_the_level(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cv = cv_json(languages=[{"name": "Almanca", "proficiency": "Orta-üstü (B2)"}])

    body = analyze(tmp_path, monkeypatch, cv=cv)

    gaps = body["scoring"]["breakdown"]["gaps"]  # type: ignore[index]
    assert all(g["type"] != "language" for g in gaps)


def test_the_cv_text_and_the_requirements_are_not_in_the_logs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")

    analyze(tmp_path, monkeypatch)

    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "German" not in logged and "Bachelor" not in logged and "Portfolio" not in logged
