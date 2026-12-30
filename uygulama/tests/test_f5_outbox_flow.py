"""F5 (kırmızı): what the request path writes to the outbox (spec/F5-SPEC.md §2, §4, §5).

F5-AC-13 to 19, 21 to 23, 36. The real application with a scripted model; the CRM address points
to a port where nothing listens and the sender waits an hour, so no request ever leaves. The rows
are read from the SQLite file and opened with the test vault key, as an auditor would.
"""

import asyncio
import json
import logging
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.llm.errors import LLMUnavailableError
from app.services.crm.client import UrllibCrmTransport
from tests.crm_fake import ENGINE_KEY, closed_port_url
from tests.evidence_helpers import (
    ANALYZE_MINE,
    CAN_EMAIL,
    CONSENT,
    VAULT_KEY,
    make_bank,
    make_evidence_app,
    mine_body,
)
from tests.match_helpers import ANALYZE, GOOD_JOB_TEXT, MatchApp, analyze_body

MARKETING = "/api/v1/consent/me/marketing"
CAREER = "/api/v1/users/me/career"
ACCOUNT = "/api/v1/users/me"


def crm_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **changes: Any) -> MatchApp:
    """The application with the CRM switched on; the sender never runs during a test."""
    settings: dict[str, Any] = {
        "crm_base_url": closed_port_url(),
        "engine_key": SecretStr(ENGINE_KEY),
        "crm_poll_seconds": 3600.0,
    }
    settings.update(changes)
    return make_evidence_app(tmp_path, monkeypatch, **settings)


def outbox(folder: Path) -> list[dict[str, Any]]:
    """Every outbox row, oldest first, with its body opened."""
    opener = Fernet(VAULT_KEY.encode())
    with sqlite3.connect(folder / "app.db") as connection:
        rows = connection.execute(
            "SELECT id, event_id, user_id, action, sealed, attempts FROM crm_outbox ORDER BY id"
        ).fetchall()
    return [
        {
            "id": row[0],
            "event_id": row[1],
            "user_id": row[2],
            "action": row[3],
            "body": json.loads(opener.decrypt(row[4]).decode("utf-8")),
            "attempts": row[5],
        }
        for row in rows
    ]


def of_kind(rows: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [row for row in rows if row["action"] == "activity" and row["body"]["kind"] == kind]


def last_usage(folder: Path, operation: str) -> tuple[int, int, int]:
    """The id, the tokens and the time of the newest usage log of ``operation``."""
    with sqlite3.connect(folder / "app.db") as connection:
        row = connection.execute(
            "SELECT id, input_tokens + output_tokens, duration_ms FROM usage_logs "
            "WHERE operation = ? ORDER BY id DESC LIMIT 1",
            (operation,),
        ).fetchone()
    assert row is not None
    return int(row[0]), int(row[1]), int(row[2])


def set_crm_ref(folder: Path, match: MatchApp, ref: str) -> None:
    with sqlite3.connect(folder / "app.db") as connection:
        connection.execute("UPDATE users SET crm_ref = ? WHERE id = ?", (ref, match.user_id.hex))


def put_ok(client: TestClient, match: MatchApp, path: str, body: dict[str, Any]) -> None:
    done = client.put(path, json=body, headers=match.headers)
    assert done.status_code == 200, done.text


# === F5-AC-13: one sealed activity per analysis, nothing raw ==========================


def test_an_analysis_writes_one_sealed_activity_with_the_score_and_no_raw_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    match = crm_app(tmp_path, monkeypatch)
    with caplog.at_level(logging.DEBUG), TestClient(match.app) as client:
        bank = make_bank(client, match)
        answer = client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers)

    assert answer.status_code == 200, answer.text
    result = answer.json()
    rows = outbox(tmp_path)
    analyses = of_kind(rows, "analysis")
    assert len(analyses) == 1
    row, body = analyses[0], analyses[0]["body"]
    log_id, tokens, ms = last_usage(tmp_path, "match_analyze")
    assert row["event_id"] == body["event_id"] == f"{match.user_id}_{log_id}"
    assert row["user_id"] == match.user_id.hex and row["attempts"] == 0
    assert body["source"] == "kariyer.net" and body["trigger"] == "manual"
    assert body["success"] is True and body["score"] == result["score"]
    assert body.get("target_position") == result["job"]["title"]
    assert body["tokens"] == tokens and body["ms"] == ms
    assert body["required"] and set(body["missing"]) <= set(body["required"])
    assert "candidate_id" not in body

    flat = json.dumps(body, ensure_ascii=False)
    lines = [item["evidence"] for item in result["requirements"] if item["evidence"]]
    for absent in (CAN_EMAIL, "Yalın", GOOD_JOB_TEXT[:40], *lines):
        assert absent not in flat
    stored = (tmp_path / "app.db").read_bytes()
    assert b"kariyer.net" not in stored  # sealed
    if result["job"]["title"]:
        assert result["job"]["title"].encode("utf-8") not in stored
    assert ENGINE_KEY not in caplog.text

    # Saving the CV is not reading it: no "cv" event, and the CV itself never leaves.
    assert bank and of_kind(rows, "cv") == []


# === F5-AC-14, 15: a remembered analysis, and no CRM ==================================


def test_an_analysis_from_the_memory_is_a_new_event_without_tokens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = crm_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        make_bank(client, match)
        first = client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers)
        second = client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers)

    assert first.status_code == second.status_code == 200
    assert second.json()["cache_hit"] is True
    analyses = of_kind(outbox(tmp_path), "analysis")
    assert len(analyses) == 2
    assert analyses[0]["event_id"] != analyses[1]["event_id"]
    assert analyses[1]["body"]["tokens"] == 0


def test_without_a_crm_address_nothing_is_written_and_the_analysis_is_the_same(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch, engine_key=SecretStr(ENGINE_KEY))
    with TestClient(match.app) as client:
        make_bank(client, match)
        answer = client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers)

    assert answer.status_code == 200, answer.text
    assert outbox(tmp_path) == []


# === F5-AC-16, 17, 18: consent, marketing, career =====================================


def test_a_person_without_consent_sends_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = crm_app(tmp_path, monkeypatch, consent=False)
    with TestClient(match.app) as client:
        put_ok(client, match, MARKETING, {"allow": True})
        put_ok(client, match, CAREER, {"status": "seeking"})

    assert outbox(tmp_path) == []


def test_a_change_of_the_marketing_choice_is_an_event_and_the_same_choice_is_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = crm_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        for allow in (True, True, False):
            put_ok(client, match, MARKETING, {"allow": allow})

    consents = [row for row in outbox(tmp_path) if row["action"] == "consent"]
    assert [row["body"] for row in consents] == [{"allow": True}, {"allow": False}]
    assert all(row["user_id"] == match.user_id.hex for row in consents)


def test_the_career_statement_and_taking_it_back_are_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = crm_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        for status in ("seeking", None):
            put_ok(client, match, CAREER, {"status": status})

    careers = [row["body"] for row in outbox(tmp_path) if row["action"] == "career"]
    # CRM v6 takes only its five labels; taking the statement back has no CRM value (E129).
    assert careers == [{"state": "İş arıyorum"}]


# === F5-AC-19, 21: a failed analysis, a seal that breaks ==============================


def test_a_failed_analysis_is_an_event_with_its_error_code_and_no_score(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    failure: Any = LLMUnavailableError("the model is down")  # the helper scripts errors too
    match = crm_app(tmp_path, monkeypatch, job=failure)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        answer = client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers)

    assert answer.status_code == 503, answer.text
    analyses = of_kind(outbox(tmp_path), "analysis")
    assert len(analyses) == 1
    body = analyses[0]["body"]
    assert body["success"] is False and "err" not in body  # CRM v6 forbids it (E129)
    assert not {"score", "required", "missing", "target_position"} & set(body)


def test_a_missing_outbox_table_keeps_the_analysis_and_its_usage_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    match = crm_app(tmp_path, monkeypatch)
    with caplog.at_level(logging.DEBUG), TestClient(match.app) as client:
        make_bank(client, match)
        with sqlite3.connect(tmp_path / "app.db") as connection:
            connection.execute("DROP TABLE crm_outbox")
        answer = client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers)

    assert answer.status_code == 200, answer.text
    assert last_usage(tmp_path, "match_analyze")[0] > 0
    assert "crm_outbox_write_failed" in caplog.text


def test_a_seal_that_breaks_keeps_the_analysis_and_its_usage_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from app.services.vault.sealer import Sealer

    match = crm_app(tmp_path, monkeypatch)

    def broken(self: Sealer, data: bytes) -> bytes:
        raise RuntimeError("the seal is broken")

    with caplog.at_level(logging.DEBUG), TestClient(match.app) as client:
        make_bank(client, match)
        monkeypatch.setattr(Sealer, "seal", broken)
        answer = client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers)

    assert answer.status_code == 200, answer.text
    assert last_usage(tmp_path, "match_analyze")[0] > 0
    assert of_kind(outbox(tmp_path), "analysis") == []
    assert "crm_outbox_write_failed" in caplog.text


# === F5-AC-22, 23: erasure and withdrawal =============================================


def test_deleting_an_account_with_a_waiting_event_leaves_one_erase_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = crm_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        put_ok(client, match, MARKETING, {"allow": True})
        assert len(outbox(tmp_path)) == 1  # the consent event waits
        gone = client.delete(ACCOUNT, headers=match.headers)

    assert gone.status_code == 204, gone.text
    rows = outbox(tmp_path)
    assert [(row["action"], row["user_id"]) for row in rows] == [("erase", match.user_id.hex)]
    assert rows[0]["body"] == {"external_id": str(match.user_id)}
    with sqlite3.connect(tmp_path / "app.db") as connection:
        assert connection.execute("SELECT count(*) FROM users").fetchone()[0] == 0


def test_deleting_an_account_the_crm_never_saw_sends_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = crm_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        gone = client.delete(ACCOUNT, headers=match.headers)

    assert gone.status_code == 204, gone.text
    assert outbox(tmp_path) == []


def test_deleting_a_registered_account_sends_the_erasure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = crm_app(tmp_path, monkeypatch)
    set_crm_ref(tmp_path, match, "crm-7")
    with TestClient(match.app) as client:
        gone = client.delete(ACCOUNT, headers=match.headers)

    assert gone.status_code == 204, gone.text
    rows = outbox(tmp_path)
    assert [row["action"] for row in rows] == ["erase"]
    assert rows[0]["body"] == {"external_id": str(match.user_id)}


def test_after_the_consent_is_taken_back_no_new_event_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The part of F5-AC-23 that does not depend on K-F5-2."""
    match = crm_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        withdrawn = client.delete(CONSENT, headers=match.headers)
        assert withdrawn.status_code == 200, withdrawn.text
        put_ok(client, match, MARKETING, {"allow": True})
        put_ok(client, match, CAREER, {"status": "paused"})

    assert [row for row in outbox(tmp_path) if row["action"] != "erase"] == []


# === F5-AC-36 (G11): a CRM that is down does not touch the analysis ===================


def test_with_the_crm_down_the_analysis_works_and_the_request_never_calls_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.crm import client as crm_client

    calls: list[object] = []

    def no_network(*args: object, **kwargs: object) -> object:
        calls.append(args[0] if args else kwargs)
        raise OSError("no network in this test")

    match = crm_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        make_bank(client, match)
        # The transport opens through its own opener, so that is what is watched.
        monkeypatch.setattr(crm_client._OPENER, "open", no_network)
        answer = client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers)

    assert answer.status_code == 200, answer.text
    assert calls == []
    analyses = of_kind(outbox(tmp_path), "analysis")
    assert len(analyses) == 1 and analyses[0]["attempts"] == 0


def test_the_watch_on_the_opener_sees_the_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    """Proof that the AC-36 spy is on the road the transport takes."""
    from app.services.crm import client as crm_client

    calls: list[object] = []

    def spy(*args: object, **kwargs: object) -> object:
        calls.append(args)
        raise OSError("no network in this test")

    monkeypatch.setattr(crm_client._OPENER, "open", spy)
    transport = UrllibCrmTransport("http://127.0.0.1:9", SecretStr(ENGINE_KEY), timeout=1.0)
    with pytest.raises(OSError):
        asyncio.run(transport.request("POST", "/x", {"a": 1}))
    assert len(calls) == 1


# === F5-AC-17: the marketing box of PUT /consent/me ===================================


def test_the_consent_put_writes_an_event_only_when_the_marketing_value_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.auth_helpers import POLICY

    match = crm_app(tmp_path, monkeypatch)
    base = {"policy_version": POLICY, "explicit_consent": True, "abroad_transfer": True}
    with TestClient(match.app) as client:
        for extra in ({}, {"marketing_opt_in": True}, {"marketing_opt_in": True},
                      {"marketing_opt_in": False}):
            put_ok(client, match, CONSENT, base | extra)

    consents = [row["body"] for row in outbox(tmp_path) if row["action"] == "consent"]
    assert consents == [{"allow": True}, {"allow": False}]


# === F5-AC-20: the old flows write nothing =============================================


def test_the_old_analyze_flow_writes_no_outbox_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = crm_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        answer = client.post(ANALYZE, json=analyze_body(), headers=match.headers)

    assert answer.status_code == 200, answer.text
    assert last_usage(tmp_path, "match_analyze")[0] > 0
    assert outbox(tmp_path) == []


# === F5-AC-37: the sender loop follows the CRM switch ==================================


def _watch_loop(monkeypatch: pytest.MonkeyPatch) -> dict[str, bool]:
    state = {"started": False, "cancelled": False}

    async def fake_loop(sender: object, poll: float) -> None:
        state["started"] = True
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            state["cancelled"] = True
            raise

    monkeypatch.setattr("app.main.crm_loop", fake_loop)
    return state


def test_the_sender_loop_starts_with_the_crm_and_is_cancelled_at_shutdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = _watch_loop(monkeypatch)
    match = crm_app(tmp_path, monkeypatch)
    with TestClient(match.app):
        assert state["started"] is True and state["cancelled"] is False
    assert state["cancelled"] is True


def test_the_sender_loop_does_not_start_without_the_crm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = _watch_loop(monkeypatch)
    match = make_evidence_app(tmp_path, monkeypatch, engine_key=SecretStr(ENGINE_KEY))
    with TestClient(match.app):
        pass
    assert state == {"started": False, "cancelled": False}
