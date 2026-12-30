"""F2-T4 review round 1: one flight per person, bad domains, quiet 422, clean dependency errors."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_llm_provider
from app.core.llm import LLMConfigurationError
from app.schemas.mine import AnalyzeMineRequest
from app.services.match.domain import registrable_domain
from tests.evidence_helpers import (
    ANALYZE_MINE,
    make_bank,
    make_evidence_app,
    mine_body,
    model_calls,
)
from tests.match_helpers import GOOD_JOB_TEXT


def test_concurrent_requests_of_one_person_cannot_overrun_the_quota(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    match.llm._delay = 0.3
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        with sqlite3.connect(tmp_path / "app.db") as connection:  # room for one request only
            used = connection.execute(
                "SELECT COALESCE(SUM(input_tokens + output_tokens), 0) FROM usage_logs"
            ).fetchone()[0]
            connection.execute("UPDATE users SET monthly_token_quota = ?", (used + 1,))
        before = model_calls(match)

        def ask(n: int) -> int:
            text = f"{GOOD_JOB_TEXT} Ek not {n}."
            reply = client.post(ANALYZE_MINE, json=mine_body(text), headers=match.headers)
            return int(reply.status_code)

        with ThreadPoolExecutor(3) as pool:
            codes = sorted(pool.map(ask, range(3)))
        asked = model_calls(match) - before

    assert codes == [200, 429, 429]
    assert 0 < asked <= 4  # one analysis only (a posting reading, skills, a verdict)


@pytest.mark.parametrize("value", ["127.0.0.1", "10.0.0.1", "0.0.0.0", "1.2.3.4"])
def test_ip_addresses_become_unknown(value: str) -> None:
    body = {"job_text": GOOD_JOB_TEXT, "source_domain": value}
    assert registrable_domain(AnalyzeMineRequest.model_validate(body).source_domain) == "unknown"
    assert registrable_domain(value) == "unknown"


def test_ipv6_and_unicode_idn_are_refused() -> None:
    for value in ["::1", "[::1]", "bücher.de", "İş.com"]:
        with pytest.raises(ValueError):
            AnalyzeMineRequest.model_validate({"job_text": GOOD_JOB_TEXT, "source_domain": value})


def test_case_trailing_dot_and_punycode() -> None:
    assert registrable_domain("WWW.Kariyer.NET.") == "kariyer.net"
    assert registrable_domain("www.xn--bcher-kva.de") == "xn--bcher-kva.de"
    ok = AnalyzeMineRequest.model_validate(
        {"job_text": GOOD_JOB_TEXT, "source_domain": "xn--bcher-kva.de"}
    )
    assert ok.source_domain == "xn--bcher-kva.de"
    with pytest.raises(ValueError):  # the contract is lower case; the server only tidies hosts
        AnalyzeMineRequest.model_validate({"job_text": GOOD_JOB_TEXT, "source_domain": "X.com"})


def test_a_422_does_not_echo_the_posting_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    long_text = ("Python ve SQL bilen analist aranıyor. Deneyim şart. " * 400)[:15_001]
    with TestClient(match.app, raise_server_exceptions=False) as client:
        response = client.post(ANALYZE_MINE, json=mine_body(long_text), headers=match.headers)
    assert response.status_code == 422
    for start in range(0, len(long_text) - 50, 25):
        assert long_text[start : start + 50] not in response.text
    for model in (AnalyzeMineRequest,):
        assert model.model_config.get("hide_input_in_errors") is True


def test_a_failing_provider_gives_a_clear_error_not_a_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)

    def broken() -> object:
        raise LLMConfigurationError("no key")

    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        match.app.dependency_overrides[get_llm_provider] = broken
        response = client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers)
    assert response.status_code in {500, 503}
    assert response.json()["code"] in {"llm_configuration_error", "llm_unavailable"}
