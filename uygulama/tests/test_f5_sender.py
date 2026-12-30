"""F5 (kırmızı): the sender and its transport, against a fake CRM (G11; spec/F5-SPEC.md §4.4).

F5-AC-24 to 32, 34, 35. Rows are put in the outbox with the repository of F5-T1 (so these tests do
not wait for F5-T3), the clock is fixed, and the CRM is ``tests/crm_fake.py``: in process for the
rules, behind a real HTTP server on 127.0.0.1 for the transport. Nothing reaches a real CRM.
"""

import asyncio
import json
import logging
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from app.core.config import Settings
from app.core.database import Database
from tests.crm_fake import (
    ENGINE_KEY,
    PREFIX,
    FakeCrm,
    FakeCrmServer,
    FakeTransport,
    closed_port_url,
)
from tests.evidence_helpers import VAULT_KEY
from tests.test_auth_api import auth_settings, seed

NOW = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
CANDIDATE = f"POST {PREFIX}/candidate"
ACTIVITY = f"POST {PREFIX}/activity"


def crm_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **changes: Any) -> Settings:
    values: dict[str, Any] = {
        "vault_key": SecretStr(VAULT_KEY),
        "crm_base_url": "http://127.0.0.1:9",
        "engine_key": SecretStr(ENGINE_KEY),
        "crm_retry_base_seconds": 2.0,
        "crm_retry_max_seconds": 60.0,
        "crm_max_attempts": 3,
        "crm_batch_size": 50,
        "crm_timeout_seconds": 2.0,
    }
    values.update(changes)
    return auth_settings(tmp_path, monkeypatch).model_copy(update=values)


def seal(body: dict[str, Any]) -> bytes:
    return Fernet(VAULT_KEY.encode()).encrypt(json.dumps(body).encode("utf-8"))


def activity(user_id: uuid.UUID, number: int = 1) -> dict[str, Any]:
    return {
        "event_id": f"{user_id}_{number}",
        "kind": "analysis",
        "success": True,
        "trigger": "manual",
        "source": "kariyer.net",
        "ms": 1200,
        "tokens": 900,
        "score": 70.0,
        "target_position": "Veri Analisti Stajyeri",
        "required": ["power bi", "python"],
        "missing": ["power bi"],
    }


async def _enqueue(
    settings: Settings, user_id: uuid.UUID, action: str, body: dict[str, Any], event_id: str
) -> int:
    from app.db.repositories.crm_outbox import CrmOutboxRepository

    database = Database(settings)
    try:
        async with database.session() as session:
            repository = CrmOutboxRepository(session)
            row = await repository.add(
                event_id=event_id,
                user_id=user_id,
                action=action,
                sealed=seal(body),
                occurred_at=NOW,
                next_attempt_at=NOW,
            )
            await repository.commit()
            return int(row)
    finally:
        await database.dispose()


def enqueue(
    settings: Settings,
    user_id: uuid.UUID,
    action: str,
    body: dict[str, Any],
    event_id: str | None = None,
) -> int:
    chosen = event_id or str(body.get("event_id") or f"{action}:{user_id}:{uuid.uuid4().hex}")
    return asyncio.run(_enqueue(settings, user_id, action, body, chosen))


async def _round(settings: Settings, transport: Any, at: datetime) -> Any:
    from app.services.crm.sender import CrmSender

    database = Database(settings)
    try:
        sender = CrmSender(database, settings, transport, clock=lambda: at)
        return await sender.run_once()
    finally:
        await database.dispose()


def run_round(settings: Settings, transport: Any, at: datetime = NOW) -> Any:
    return asyncio.run(_round(settings, transport, at))


async def _due(settings: Settings, at: datetime) -> list[Any]:
    from app.db.repositories.crm_outbox import CrmOutboxRepository

    database = Database(settings)
    try:
        async with database.session() as session:
            return list(await CrmOutboxRepository(session).due(at, 100))
    finally:
        await database.dispose()


def due(settings: Settings, at: datetime) -> list[Any]:
    return asyncio.run(_due(settings, at))


def crm_ref(folder: Path, user_id: uuid.UUID) -> str | None:
    with sqlite3.connect(folder / "app.db") as connection:
        row = connection.execute(
            "SELECT crm_ref FROM users WHERE id = ?", (user_id.hex,)
        ).fetchone()
    return None if row is None else row[0]


def set_crm_ref(folder: Path, user_id: uuid.UUID, ref: str) -> None:
    with sqlite3.connect(folder / "app.db") as connection:
        connection.execute("UPDATE users SET crm_ref = ? WHERE id = ?", (ref, user_id.hex))


def later(seconds: float) -> datetime:
    return NOW + timedelta(seconds=seconds)


# === F5-AC-24, 25: the candidate first, then the activity =============================


def test_the_first_event_registers_the_candidate_then_sends_the_activity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "ayse")
    enqueue(settings, user, "activity", activity(user))
    crm = FakeCrm()

    report = run_round(settings, FakeTransport(crm))

    assert crm.paths() == [CANDIDATE, ACTIVITY]
    assert crm.seen[0].body == {
        "external_id": str(user),
        "name": f"Aday-{str(user)[:8]}",
        "allow": False,
    }
    assert crm.seen[1].body == activity(user) | {"candidate_id": "crm-1"}
    assert crm_ref(tmp_path, user) == "crm-1"
    assert report.sent == 1 and report.retried == 0 and report.dropped == 0
    assert due(settings, later(86_400)) == []  # delivered rows are deleted


def test_a_registered_candidate_is_not_registered_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "ayse")
    enqueue(settings, user, "activity", activity(user, 1))
    enqueue(settings, user, "activity", activity(user, 2))
    crm = FakeCrm()

    run_round(settings, FakeTransport(crm))
    enqueue(settings, user, "activity", activity(user, 3))
    run_round(settings, FakeTransport(crm), later(1))

    assert crm.paths() == [CANDIDATE, ACTIVITY, ACTIVITY, ACTIVITY]
    assert set(crm.activities) == {f"{user}_1", f"{user}_2", f"{user}_3"}


# === F5-AC-26 (G11): a lost reply is not a second record ==============================


def test_a_lost_reply_sends_the_same_body_again_and_the_crm_keeps_one_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "ayse")
    enqueue(settings, user, "activity", activity(user))
    crm = FakeCrm(script=["ok", "lose"])  # the candidate answers; the activity reply is lost

    first = run_round(settings, FakeTransport(crm))
    waiting = due(settings, later(2))
    second = run_round(settings, FakeTransport(crm), later(2))

    assert first.sent == 0 and first.retried == 1
    assert len(waiting) == 1 and waiting[0].attempts == 1
    assert second.sent == 1
    sent = [item.body for item in crm.seen if f"{item.method} {item.path}" == ACTIVITY]
    assert len(sent) == 2 and sent[0] == sent[1]
    assert list(crm.activities) == [f"{user}_1"]
    assert due(settings, later(86_400)) == []


# === F5-AC-27: waiting longer after each failure, then giving up ======================


def test_a_temporary_failure_waits_longer_each_time_and_is_dropped_after_the_last_try(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "ayse")
    enqueue(settings, user, "activity", activity(user))
    crm = FakeCrm(script=["ok", 503, ConnectionError("down"), TimeoutError("slow")])

    run_round(settings, FakeTransport(crm))  # candidate ok, activity 503
    assert due(settings, later(1.9)) == []
    [row] = due(settings, later(2))
    assert row.attempts == 1 and row.last_error == "http_503"

    run_round(settings, FakeTransport(crm), later(2))  # 2 s after: connection error
    assert due(settings, later(2 + 3.9)) == []
    [row] = due(settings, later(2 + 4))
    assert row.attempts == 2 and row.last_error == "unreachable"

    with caplog.at_level(logging.INFO):
        report = run_round(settings, FakeTransport(crm), later(6))  # the third and last try
    assert report.dropped == 1
    assert due(settings, later(86_400)) == []
    assert "crm_event_dropped" in caplog.text
    assert ENGINE_KEY not in caplog.text


# === F5-AC-28: a bug of the code is dropped at once ===================================


@pytest.mark.parametrize("status", [409, 422])
def test_a_conflict_or_a_rejected_body_is_dropped_at_once_and_logged_without_the_body(
    status: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "ayse")
    enqueue(settings, user, "activity", activity(user))
    crm = FakeCrm(script=["ok", status])

    with caplog.at_level(logging.DEBUG):
        report = run_round(settings, FakeTransport(crm))

    assert report.dropped == 1 and report.sent == 0
    assert due(settings, later(86_400)) == []
    assert "crm_event_dropped" in caplog.text and str(status) in caplog.text
    assert "power bi" not in caplog.text and ENGINE_KEY not in caplog.text


# === F5-AC-29: a stale candidate id ===================================================


def test_a_stale_candidate_id_is_registered_again_in_the_same_round(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "ayse")
    set_crm_ref(tmp_path, user, "crm-stale")
    enqueue(settings, user, "activity", activity(user))
    crm = FakeCrm()

    report = run_round(settings, FakeTransport(crm))

    assert crm.paths() == [ACTIVITY, CANDIDATE, ACTIVITY]
    assert report.sent == 1
    assert crm_ref(tmp_path, user) == "crm-1"
    assert crm.activities[f"{user}_1"]["candidate_id"] == "crm-1"


# === F5-AC-30, 31: a wrong key stops the round; one person's failure waits alone ======


def test_a_rejected_key_stops_the_round_and_keeps_the_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    first = seed(settings, "ayse")
    second = seed(settings, "veli")
    enqueue(settings, first, "activity", activity(first))
    enqueue(settings, second, "activity", activity(second))
    crm = FakeCrm(script=[403])

    with caplog.at_level(logging.DEBUG):
        report = run_round(settings, FakeTransport(crm))

    assert len(crm.seen) == 1  # nobody else is tried with a key the CRM refuses
    assert report.retried == 1 and report.sent == 0 and report.dropped == 0
    assert "crm_key_rejected" in caplog.text and ENGINE_KEY not in caplog.text
    waiting = due(settings, later(86_400))
    assert len(waiting) == 2 and sorted(row.attempts for row in waiting) == [0, 1]


def test_a_failed_row_holds_back_the_later_rows_of_that_person_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    first = seed(settings, "ayse")
    second = seed(settings, "veli")
    enqueue(settings, first, "activity", activity(first, 1))
    enqueue(settings, first, "activity", activity(first, 2))
    enqueue(settings, second, "activity", activity(second, 1))
    crm = FakeCrm(script=["ok", 503])  # the first person's candidate, then their first activity

    run_round(settings, FakeTransport(crm))

    assert crm.paths() == [CANDIDATE, ACTIVITY, CANDIDATE, ACTIVITY]
    assert list(crm.activities) == [f"{second}_1"]
    assert {row.event_id for row in due(settings, later(86_400))} == {
        f"{first}_1",
        f"{first}_2",
    }


# === F5-AC-32, 34: consent, erasure, marketing, career ================================


def test_the_event_of_a_person_without_consent_is_dropped_without_a_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "veli", consent=False)
    enqueue(settings, user, "activity", activity(user))
    crm = FakeCrm()

    report = run_round(settings, FakeTransport(crm))

    assert crm.seen == []
    assert report.dropped == 1
    assert due(settings, later(86_400)) == []


def test_the_erasure_is_sent_whatever_the_consent_and_a_404_is_done(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    gone = uuid.uuid4()  # the account no longer exists
    enqueue(settings, gone, "erase", {"external_id": str(gone)}, event_id=f"erase:{gone}:1")
    crm = FakeCrm()

    report = run_round(settings, FakeTransport(crm))

    assert crm.paths() == [f"DELETE {PREFIX}/candidates/{gone}"]
    assert report.sent == 1
    assert due(settings, later(86_400)) == []


def test_a_registered_candidate_is_deleted_when_the_account_is_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F5-AC-33: the CRM first learns the person, then the erasure removes it."""
    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "ayse")
    enqueue(settings, user, "activity", activity(user))
    crm = FakeCrm()
    run_round(settings, FakeTransport(crm))
    assert str(user) in crm.candidates

    enqueue(settings, user, "erase", {"external_id": str(user)}, event_id=f"erase:{user}:1")
    run_round(settings, FakeTransport(crm), later(60))

    assert crm.paths()[-1] == f"DELETE {PREFIX}/candidates/{user}"
    assert crm.deleted == [str(user)] and str(user) not in crm.candidates


def test_the_erasure_is_never_dropped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    gone = uuid.uuid4()
    enqueue(settings, gone, "erase", {"external_id": str(gone)}, event_id=f"erase:{gone}:1")
    crm = FakeCrm(script=[503, 503, 503, 503, 503])

    for hour in range(5):  # more failures than CRM_MAX_ATTEMPTS (3)
        run_round(settings, FakeTransport(crm), later(3600 * hour))

    [row] = due(settings, later(86_400))
    assert row.action == "erase" and row.attempts == 5


def test_the_marketing_choice_and_the_career_go_to_their_own_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "ayse")
    enqueue(settings, user, "consent", {"allow": True})
    enqueue(settings, user, "career", {"state": "İş arıyorum"})
    crm = FakeCrm()

    report = run_round(settings, FakeTransport(crm))

    assert crm.paths() == [
        CANDIDATE,
        f"PUT {PREFIX}/candidates/{user}/consent",
        f"POST {PREFIX}/career",
    ]
    assert crm.seen[1].body == {"allow": True}
    assert crm.seen[2].body == {"candidate_id": "crm-1", "state": "İş arıyorum"}
    assert crm.allow[str(user)] is True
    assert report.sent == 2


# === F5-AC-35: the real transport, against a fake CRM behind HTTP =====================


def test_the_transport_sends_the_engine_key_header_and_json() -> None:
    from app.services.crm.client import UrllibCrmTransport

    with FakeCrmServer() as server:
        transport = UrllibCrmTransport(server.base_url, SecretStr(ENGINE_KEY), timeout=2.0)
        reply = asyncio.run(
            transport.request(
                "POST",
                f"{PREFIX}/candidate",
                {"external_id": str(uuid.UUID(int=7)), "name": "Aday-00000000", "allow": False},
            )
        )
        wrong = UrllibCrmTransport(server.base_url, SecretStr("another-key-0000"), timeout=2.0)
        refused = asyncio.run(
            wrong.request("POST", f"{PREFIX}/candidate", {"external_id": "x", "name": "y"})
        )

    assert reply.status == 201 and reply.body["candidate_id"] == "crm-1"
    seen = server.crm.seen[0]
    assert seen.headers["x-engine-key"] == ENGINE_KEY
    assert seen.headers["content-type"].startswith("application/json")
    assert refused.status == 403  # an answer, not an exception


def test_an_unreachable_crm_is_an_os_error_that_does_not_carry_the_key() -> None:
    from app.services.crm.client import CrmUnreachableError, UrllibCrmTransport

    transport = UrllibCrmTransport(closed_port_url(), SecretStr(ENGINE_KEY), timeout=1.0)

    with pytest.raises(CrmUnreachableError) as error:
        asyncio.run(transport.request("POST", f"{PREFIX}/candidate", {"external_id": "x"}))

    assert isinstance(error.value, OSError)
    assert ENGINE_KEY not in str(error.value) and ENGINE_KEY not in repr(error.value)


def test_a_whole_round_over_http_delivers_the_event_and_logs_no_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from app.services.crm.client import UrllibCrmTransport

    with FakeCrmServer() as server:
        settings = crm_settings(tmp_path, monkeypatch, crm_base_url=server.base_url)
        user = seed(settings, "ayse")
        enqueue(settings, user, "activity", activity(user))
        transport = UrllibCrmTransport(server.base_url, SecretStr(ENGINE_KEY), timeout=2.0)
        with caplog.at_level(logging.DEBUG):
            report = run_round(settings, transport)

    assert report.sent == 1
    assert list(server.crm.activities) == [f"{user}_1"]
    assert ENGINE_KEY not in caplog.text


# === The name on the saved CV (Emir, 22.12.2026) ======================================


def save_cv(settings: Settings, user_id: uuid.UUID, full_name: str | None) -> None:
    from app.db.repositories.vault import VaultRepository
    from app.services.alerts.scheduler import vault_for
    from tests.evidence_helpers import can_cv

    cv = can_cv()
    cv = cv.model_copy(update={"contact": cv.contact.model_copy(update={"full_name": full_name})})

    async def run() -> None:
        database = Database(settings)
        try:
            async with database.session() as session:
                await vault_for(VaultRepository(session), settings).save_cv(user_id, cv)
        finally:
            await database.dispose()

    asyncio.run(run())


def test_a_person_with_a_saved_cv_is_registered_with_their_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "ayse")
    save_cv(settings, user, "  Ayşe   Yılmaz ")
    enqueue(settings, user, "activity", activity(user))
    crm = FakeCrm()

    run_round(settings, FakeTransport(crm))

    assert crm.paths() == [CANDIDATE, ACTIVITY]
    assert crm.names[str(user)] == "Ayşe Yılmaz"


def test_a_cv_saved_later_sends_the_name_once_before_the_next_event(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "ayse")
    enqueue(settings, user, "activity", activity(user, 1))
    crm = FakeCrm()
    run_round(settings, FakeTransport(crm))
    save_cv(settings, user, "Ayşe Yılmaz")
    enqueue(settings, user, "activity", activity(user, 2))
    enqueue(settings, user, "activity", activity(user, 3))

    with caplog.at_level(logging.DEBUG):
        run_round(settings, FakeTransport(crm), later(1))

    assert crm.paths() == [CANDIDATE, ACTIVITY, CANDIDATE, ACTIVITY, ACTIVITY]
    assert crm.seen[2].body == {"external_id": str(user), "name": "Ayşe Yılmaz", "allow": False}
    assert "Yılmaz" not in caplog.text


def test_a_cv_without_a_name_keeps_the_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "ayse")
    save_cv(settings, user, None)
    enqueue(settings, user, "activity", activity(user))
    crm = FakeCrm()

    run_round(settings, FakeTransport(crm))

    assert crm.names[str(user)] == f"Aday-{str(user)[:8]}"
