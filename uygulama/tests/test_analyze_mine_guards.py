"""F2-AC-14, 15, 17, 18, 44: consent, rate limit, usage rows, quiet logs, squeezed length."""

import logging
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.schemas.mine import AnalyzeMineRequest
from app.services.evidence.bank import bank_rows
from tests.evidence_helpers import (
    ANALYZE_MINE,
    CONSENT,
    can_cv,
    make_bank,
    make_evidence_app,
    mine_body,
    model_calls,
    usage_operations,
)
from tests.match_helpers import GOOD_JOB_TEXT
from tests.test_auth_api import seed, token_for


def other_text(n: int) -> str:
    return f"{GOOD_JOB_TEXT} Ek not {n}."


def test_source_domain_is_reduced_to_the_main_domain() -> None:
    body = {"job_text": GOOD_JOB_TEXT, "source_domain": "tr.linkedin.com", "language": "tr"}
    from app.services.match.domain import registrable_domain

    assert registrable_domain(AnalyzeMineRequest.model_validate(body).source_domain) == (
        "linkedin.com"
    )


def test_no_key_no_consent_and_withdrawn_consent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    unconsented = make_evidence_app(tmp_path / "a", monkeypatch, consent=False)
    with TestClient(unconsented.app, raise_server_exceptions=False) as client:
        no_consent = client.post(ANALYZE_MINE, json=mine_body(), headers=unconsented.headers)
        no_key = client.post(ANALYZE_MINE, json=mine_body())
    assert no_key.status_code == 401
    assert (no_consent.status_code, no_consent.json()["code"]) == (403, "consent_required")

    match = make_evidence_app(tmp_path / "b", monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        assert client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers).status_code == 200
        assert client.delete(CONSENT, headers=match.headers).status_code == 200
        after = client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers)
    assert (after.status_code, after.json()["code"]) == (403, "consent_required")


def test_seventh_request_in_a_minute_is_rate_limited_before_the_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    other = seed(match.settings, "mehmet")
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        first = [
            client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers) for _ in range(6)
        ]  # the cache answers five of them: a hit counts too
        asked = model_calls(match)
        seventh = client.post(ANALYZE_MINE, json=mine_body(other_text(1)), headers=match.headers)
        neighbour = client.post(
            ANALYZE_MINE,
            json=mine_body(),
            headers={"Authorization": f"Bearer {token_for(other)}"},
        )

    assert [r.status_code for r in first] == [200] * 6
    assert seventh.status_code == 429 and seventh.json()["code"] == "rate_limited"
    assert int(seventh.headers["retry-after"]) >= 1
    assert model_calls(match) == asked
    assert neighbour.status_code != 429  # another person (no bank: 404) is not affected


def test_hourly_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    match = make_evidence_app(tmp_path, monkeypatch, analyze_mine_per_hour=2)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        codes = [
            client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers).status_code
            for _ in range(3)
        ]
    assert codes == [200, 200, 429]


def test_every_request_writes_one_usage_row_and_a_cache_hit_costs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        before = len(usage_operations(tmp_path))
        client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers)
        client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers)
    operations = usage_operations(tmp_path)
    assert operations[before:] == ["match_analyze", "match_analyze"]
    with sqlite3.connect(tmp_path / "app.db") as connection:
        rows = connection.execute(
            "SELECT input_tokens, output_tokens, success FROM usage_logs"
            " WHERE operation = 'match_analyze' ORDER BY id"
        ).fetchall()
    assert rows[0][0] > 0 and rows[0][2] == 1
    assert rows[1] == (0, 0, 1)


def test_logs_hold_no_posting_text_skill_evidence_or_domain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    domain = "ornekilan-gizli.com"
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        caplog.clear()
        with caplog.at_level(logging.DEBUG):
            first = client.post(
                ANALYZE_MINE, json=mine_body(source_domain=domain), headers=match.headers
            )
            second = client.post(
                ANALYZE_MINE, json=mine_body(source_domain=domain), headers=match.headers
            )
    assert first.status_code == 200 and second.status_code == 200
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert logged  # something was logged, so the check below means something
    forbidden = [domain, GOOD_JOB_TEXT[:60], GOOD_JOB_TEXT[-60:]]
    forbidden += [item["requirement"] for item in first.json()["requirements"]]
    forbidden += [row.evidence for row in bank_rows(can_cv())]
    forbidden += [item["evidence"] for item in first.json()["requirements"] if item["evidence"]]
    for text in forbidden:
        assert text not in logged, text


def squeezed_text(length: int, spaces: int) -> str:
    """A text of exactly ``length`` characters once spaces are squeezed, padded with blanks."""
    squeezed = " ".join(GOOD_JOB_TEXT.split())
    filler = ("analist " * (length // 8 + 1))[: length - len(squeezed) - 1].rstrip()
    words = f"{squeezed} {filler}"
    words = words + "x" * (length - len(words)) if len(words) < length else words[:length]
    return words + "\n" + " " * (spaces - 1)


def test_length_is_measured_after_spaces_are_squeezed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    short = ("kısa metin " * 40)[:299] + " " * 5000
    assert len(" ".join(short.split())) == 299
    roomy = squeezed_text(14_500, 3000)
    assert len(" ".join(roomy.split())) == 14_500 and len(roomy) > 15_000
    raw_too_big = "a " * 30_001
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        codes = [
            client.post(ANALYZE_MINE, json=mine_body(text), headers=match.headers).status_code
            for text in (short, roomy, raw_too_big)
        ]
    assert codes == [422, 200, 422]
