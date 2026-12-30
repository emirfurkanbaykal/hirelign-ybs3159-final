"""``POST /api/v1/match/analyze-mine`` scores the whole saved CV against the posting."""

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
from tests.match_helpers import ANALYZE, GOOD_JOB_TEXT, cv_json


def test_without_a_saved_cv_it_is_a_404_and_no_model_is_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        nothing = client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers)
        asked = model_calls(match)
        make_bank(client, match)
        with_cv = client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers)

    assert (nothing.status_code, nothing.json()["code"]) == (404, "saved_cv_not_found")
    assert asked == 0
    assert with_cv.status_code == 200, with_cv.text
    from app.schemas.mine import AnalyzeMineResponse

    assert with_cv.headers["cache-control"] == "no-store"
    answer = AnalyzeMineResponse.model_validate(with_cv.json())
    assert answer.schema_version == 2 and 0 <= answer.score <= 100
    assert answer.posting.has_requirements


def test_it_gives_the_score_of_the_web_analysis_and_the_lines_reach_the_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same CV and the same text: one engine, one score (R10). The text keeps its lines."""
    text = (
        "Aranan Nitelikler\n- Python ile veri analizi\n- SQL ve Docker bilgisi\n\n"
        "Görevler\n- Tableau ile haftalık pano hazırlamak\n- Ekiple birlikte çalışmak\n"
        + "Ekibimiz haftalık raporları hazırlar ve sonuçları sade bir dille anlatır. " * 4
    )
    job = posting_answer(
        title="Veri Analisti", mandatory=["Python", "SQL", "Docker", "Tableau"], preferred=[]
    )
    match = make_evidence_app(tmp_path, monkeypatch, job=job, job_posting_cache_entries=0)
    sent: list[str] = []
    ask = match.llm.generate_structured

    async def listening(*, system: str, user: str, schema: Any) -> Any:
        sent.append(user)
        return await ask(system=system, user=user, schema=schema)

    monkeypatch.setattr(match.llm, "generate_structured", listening)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        mine = client.post(ANALYZE_MINE, json=mine_body(text), headers=match.headers)
        body = {"cv": can_cv().model_dump(mode="json"), "job_text": text, "language": "en"}
        web = client.post(ANALYZE, json=body, headers=match.headers)

    assert mine.status_code == web.status_code == 200, (mine.text, web.text)
    assert mine.json()["score"] == web.json()["scoring"]["score"]
    assert mine.json()["posting"] == web.json()["job"]
    names = [item["requirement"] for item in mine.json()["requirements"]]
    assert "Tableau" not in names and "Tableau" in mine.json()["not_counted"]  # a duty only
    assert any("Aranan Nitelikler\n- Python ile veri analizi\n- SQL" in text for text in sent)


def test_a_skill_added_by_hand_meets_the_requirement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = posting_answer(title="Analist", mandatory=["Python", "Power BI"], preferred=[])
    text = GOOD_JOB_TEXT + "\nAranan nitelikler: Python, Power BI."
    match = make_evidence_app(tmp_path, monkeypatch, job=job)
    richer = can_cv()
    richer.skills.technical_skills.append("Power BI")
    richer.skills.user_attested.append("Power BI")
    scores = []
    with TestClient(match.app, raise_server_exceptions=False) as client:
        for cv in (can_cv(), richer):
            make_bank(client, match, cv)
            answer = client.post(ANALYZE_MINE, json=mine_body(text), headers=match.headers)
            assert answer.status_code == 200, answer.text
            scores.append(answer.json()["score"])

    item = {i["requirement"]: i for i in answer.json()["requirements"]}["Power BI"]
    assert (item["status"], item["evidence"]) == ("matched", "Power BI")
    assert scores[1] > scores[0]


BAD_DOMAINS = ["https://x.com/a", "x.com/a", "x.com:8080", "a@b.com"]


def test_rejects_lengths_url_fields_and_bad_domains(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    short = (GOOD_JOB_TEXT + " ")[:299]
    long_text = ("Python ve SQL bilen analist aranıyor. " * 400)[:15_001]
    assert len(short.strip()) == 299 and len(long_text) == 15_001
    bad_bodies = [
        mine_body(short),
        mine_body(long_text),
        mine_body(url="https://www.kariyer.net/ilan/123"),
        mine_body(cv=cv_json()),
        *(mine_body(source_domain=domain) for domain in BAD_DOMAINS),
    ]

    with TestClient(match.app, raise_server_exceptions=False) as client:
        responses = [client.post(ANALYZE_MINE, json=b, headers=match.headers) for b in bad_bodies]

    assert [r.status_code for r in responses] == [422] * len(bad_bodies)
    assert model_calls(match) == 0  # refused before any model is asked
