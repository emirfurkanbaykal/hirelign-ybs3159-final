"""F5 review round 1 (Gemini findings): float score, policy version, order, ids, crm_off."""

import asyncio
import logging
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.database import Database
from tests.crm_fake import FakeCrm, FakeTransport
from tests.evidence_helpers import make_evidence_app
from tests.test_auth_api import seed
from tests.test_f5_sender import (
    NOW,
    activity,
    crm_settings,
    due,
    enqueue,
    run_round,
)


def test_the_score_goes_to_the_crm_as_a_float() -> None:
    from app.services.crm.events import activity_body
    from tests.test_f5_events import a_summary

    made = activity_body(
        event_id="e_1", kind="analysis", success=True, ms=1, tokens=1, source=None,
        summary=a_summary(), occurred_at=NOW, send_occurred_at=False,
    )
    assert type(made["score"]) is float and made["score"] == 70.0


def test_a_source_longer_than_sixty_characters_is_not_sent() -> None:
    from app.services.crm.events import crm_source

    assert crm_source("a" * 70 + ".com") is None
    assert crm_source("kariyer.net") == "kariyer.net"


def test_an_event_of_an_old_policy_version_is_dropped_without_a_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "veli")
    enqueue(settings, user, "activity", activity(user))
    crm = FakeCrm()

    newer = settings.model_copy(update={"privacy_policy_version": "2099-01"})
    report = run_round(newer, FakeTransport(crm))

    assert crm.seen == [] and report.dropped == 1
    assert due(settings, NOW + timedelta(days=1)) == []


def test_the_erasure_is_sent_even_if_the_vault_key_no_longer_opens_the_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from cryptography.fernet import Fernet
    from pydantic import SecretStr

    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "ayse")
    enqueue(settings, user, "erase", {"external_id": str(user)})
    other = settings.model_copy(update={"vault_key": SecretStr(Fernet.generate_key().decode())})
    crm = FakeCrm()
    crm.candidates[str(user)] = "crm-1"

    run_round(other, FakeTransport(crm))

    assert crm.deleted == [str(user)]


def test_a_delayed_row_holds_back_the_later_rows_of_that_person_in_the_next_round(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.db.repositories.crm_outbox import CrmOutboxRepository

    settings = crm_settings(tmp_path, monkeypatch)
    first = seed(settings, "ayse")
    second = seed(settings, "veli")
    one = enqueue(settings, first, "activity", activity(first, 1))
    enqueue(settings, first, "consent", {"allow": False})
    enqueue(settings, second, "activity", activity(second, 1))

    async def delay() -> None:
        database = Database(settings)
        try:
            async with database.session() as session:
                repository = CrmOutboxRepository(session)
                await repository.retry_later(
                    one, attempts=1, next_attempt_at=NOW + timedelta(seconds=30), last_error="x"
                )
                await repository.commit()
        finally:
            await database.dispose()

    asyncio.run(delay())

    waiting = due(settings, NOW)
    assert [row.user_id for row in waiting] == [second]
    assert len(due(settings, NOW + timedelta(seconds=60))) == 3


def test_two_state_events_at_the_same_moment_get_different_ids() -> None:
    import re

    from app.services.crm.outbox import CrmOutboxWriter

    made = {CrmOutboxWriter._event_id("consent", uuid.uuid4(), NOW) for _ in range(1)}
    user = uuid.uuid4()
    ids = {CrmOutboxWriter._event_id("career", user, NOW) for _ in range(50)}
    assert len(ids) == 50 and made
    assert all(len(item) <= 80 and re.fullmatch(r"[a-zA-Z0-9_:-]+", item) for item in ids)


def test_a_switched_off_crm_is_logged_with_a_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    with caplog.at_level(logging.INFO), TestClient(match.app):
        pass
    lines = [r.getMessage() for r in caplog.records if "crm_off" in r.getMessage()]
    assert len(lines) == 1 and "reason=" in lines[0]
    assert "crm_base_url" in lines[0] or "base_url" in lines[0]


def test_the_package_scan_sees_a_yaml_key_and_a_password_in_an_address() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "package_engine", Path(__file__).resolve().parents[1] / "scripts" / "package_engine.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    import sys

    sys.modules["package_engine"] = module
    spec.loader.exec_module(module)
    yaml = b"ENGINE_KEY: abcdefghijklmnopqrstuvwxyz\n"
    url = b"DATABASE_URL=postgresql://user:Sup3rS3cretPw@db.example.com/app\n"
    assert module.scan_for_secrets("deploy/values.yaml", yaml) is not None
    assert module.scan_for_secrets("deploy/app.conf", url) is not None
    assert module.scan_for_secrets("README.md", b"postgresql://user:password@localhost/db") is None
