"""F5 K4 round 1 (BV-01, 02, 04, 05, 08): withdrawals, skill names, erasure, robustness."""

import http.client
import logging
import re
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.services.crm.client import CrmUnreachableError, UrllibCrmTransport
from tests.crm_fake import PREFIX, FakeCrm, FakeTransport
from tests.evidence_helpers import CONSENT, make_evidence_app
from tests.test_auth_api import seed
from tests.test_f5_events import requirement, response
from tests.test_f5_outbox_flow import (
    ACCOUNT,
    CAREER,
    MARKETING,
    crm_app,
    outbox,
    put_ok,
)
from tests.test_f5_outbox_flow import (
    set_crm_ref as set_ref_for_app,
)
from tests.test_f5_sender import (
    activity,
    crm_ref,
    crm_settings,
    due,
    enqueue,
    later,
    run_round,
    set_crm_ref,
)

SKILL = re.compile(r"[\w #+./&-]{1,60}")


# === BV-01: a withdrawal needs no consent =============================================


def test_a_marketing_withdrawal_is_written_without_the_consent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = crm_app(tmp_path, monkeypatch, consent=False)
    with TestClient(match.app) as client:
        put_ok(client, match, MARKETING, {"allow": True})
        put_ok(client, match, MARKETING, {"allow": False})

    consents = [row["body"] for row in outbox(tmp_path) if row["action"] == "consent"]
    assert consents == [{"allow": False}]


def test_a_withdrawal_row_is_sent_to_a_person_without_the_consent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "veli", consent=False)
    set_crm_ref(tmp_path, user, "crm-1")
    enqueue(settings, user, "consent", {"allow": False})
    enqueue(settings, user, "consent", {"allow": True})
    crm = FakeCrm()
    crm.candidates[str(user)] = "crm-1"
    crm.allow[str(user)] = True

    report = run_round(settings, FakeTransport(crm))

    assert crm.allow[str(user)] is False
    assert crm.paths() == [f"PUT {PREFIX}/candidates/{user}/consent"]
    assert report.sent == 1 and report.dropped == 1


def test_a_withdrawal_row_is_sent_after_the_policy_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "veli")
    set_crm_ref(tmp_path, user, "crm-1")
    enqueue(settings, user, "consent", {"allow": False})
    crm = FakeCrm()
    crm.candidates[str(user)] = "crm-1"
    crm.allow[str(user)] = True

    newer = settings.model_copy(update={"privacy_policy_version": "2099-01"})
    run_round(newer, FakeTransport(crm))

    assert crm.allow[str(user)] is False


def test_a_withdrawal_for_a_person_the_crm_never_saw_sends_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    user = seed(settings, "veli", consent=False)
    enqueue(settings, user, "consent", {"allow": False})
    crm = FakeCrm()

    run_round(settings, FakeTransport(crm))

    assert crm.seen == [] and due(settings, later(86_400)) == []


def test_accepting_the_policy_again_corrects_a_marketing_yes_the_crm_missed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.auth_helpers import POLICY

    match = crm_app(tmp_path, monkeypatch, consent=False)
    base = {"policy_version": POLICY, "explicit_consent": True, "abroad_transfer": True}
    with TestClient(match.app) as client:
        put_ok(client, match, MARKETING, {"allow": True})  # no consent: no event
        assert outbox(tmp_path) == []
        put_ok(client, match, CONSENT, base)

    consents = [row["body"] for row in outbox(tmp_path) if row["action"] == "consent"]
    assert consents == [{"allow": True}]


# === BV-04: skill names the CRM accepts ===============================================


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("İş sağlığı", "iş sağlığı"),
        ("İnsan Kaynakları", "insan kaynakları"),
        ("Veri Analizi (Excel, SQL)", "veri analizi excel sql"),
        ("C++", "c++"),
        ("  Örnek   Araç ", "örnek araç"),
    ],
)
def test_a_skill_name_is_one_the_crm_pattern_takes(raw: str, expected: str) -> None:
    from app.services.crm.events import crm_skill

    made = crm_skill(raw)
    assert made == expected
    assert SKILL.fullmatch(made) and "\u0307" not in made


def test_a_long_skill_name_is_cut_to_sixty_and_an_empty_one_is_dropped() -> None:
    from app.services.crm.events import crm_skill, summarize

    assert len(crm_skill("Örnek " + "a" * 100)) <= 60
    assert crm_skill("(((")  == ""
    summary = summarize(
        response(
            [requirement("((("), requirement("Örnek (Araç), İş sağlığı"), requirement("x" * 90)]
        )
    )
    assert all(SKILL.fullmatch(name) for name in summary.required)
    assert "(((" not in summary.required and len(summary.required) == 2
    assert set(summary.missing) <= set(summary.required)


def test_two_names_that_become_one_are_sent_once() -> None:
    from app.services.crm.events import summarize

    summary = summarize(response([requirement("Örnek (Araç)"), requirement("Örnek Araç")]))
    assert summary.required == ("örnek araç",)


def test_the_fake_crm_refuses_what_the_real_one_refuses() -> None:
    from tests.crm_fake import _refuse

    ok = {"event_id": "e_1", "required": ["a b"], "missing": ["a b"]}
    path = f"{PREFIX}/activity"
    assert _refuse("POST", path, ok) is None
    assert _refuse("POST", path, {**ok, "required": ["a (b)"], "missing": []})
    assert _refuse("POST", path, {**ok, "required": ["i\u0307"], "missing": []})
    assert _refuse("POST", path, {**ok, "required": ["a" * 61], "missing": []})
    assert _refuse("POST", path, {**ok, "required": [], "missing": ["a"]})


# === BV-05: the erasure is written even when the CRM is off now =======================


def test_an_account_the_crm_knows_leaves_an_erase_row_although_the_crm_is_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)  # no CRM address, but a vault key
    set_ref_for_app(tmp_path, match, "crm-7")
    with TestClient(match.app) as client:
        gone = client.delete(ACCOUNT, headers=match.headers)

    assert gone.status_code == 204, gone.text
    assert [row["action"] for row in outbox(tmp_path)] == ["erase"]


def test_a_crm_that_is_off_writes_no_other_event(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        put_ok(client, match, MARKETING, {"allow": True})
        put_ok(client, match, MARKETING, {"allow": False})
        put_ok(client, match, CAREER, {"status": "seeking"})

    assert outbox(tmp_path) == []


def test_an_account_the_crm_knows_without_a_vault_key_is_deleted_with_a_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch, vault_key=False)
    set_ref_for_app(tmp_path, match, "crm-7")
    with caplog.at_level(logging.WARNING), TestClient(match.app) as client:
        gone = client.delete(ACCOUNT, headers=match.headers)

    assert gone.status_code == 204, gone.text
    lines = [r.getMessage() for r in caplog.records if "crm_erase_unsealable" in r.getMessage()]
    assert len(lines) == 1 and "crm-7" not in lines[0]


@pytest.mark.parametrize("status", [409, 422])
def test_the_erasure_is_tried_again_after_a_conflict_or_a_rejection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    gone = uuid.uuid4()
    enqueue(settings, gone, "erase", {"external_id": str(gone)}, event_id=f"erase:{gone}:1")
    crm = FakeCrm(script=[status])

    report = run_round(settings, FakeTransport(crm))

    assert report.retried == 1 and report.dropped == 0
    [row] = due(settings, later(86_400))
    assert row.action == "erase" and row.attempts == 1


# === BV-08: a surprise does not stop the round ========================================


def test_a_half_read_answer_is_an_unreachable_crm(monkeypatch: pytest.MonkeyPatch) -> None:
    from pydantic import SecretStr

    from app.services.crm import client

    def broken(*args: object, **kwargs: object) -> object:
        raise http.client.IncompleteRead(b"x")

    monkeypatch.setattr(client._OPENER, "open", broken)
    transport = UrllibCrmTransport("http://127.0.0.1:9", SecretStr("k"), 1.0)
    with pytest.raises(CrmUnreachableError):
        transport._blocking("GET", "/x", None)

    def bad_line(*args: object, **kwargs: object) -> object:
        raise http.client.BadStatusLine("x")

    monkeypatch.setattr(client._OPENER, "open", bad_line)
    with pytest.raises(CrmUnreachableError):
        transport._blocking("GET", "/x", None)


def test_an_unexpected_error_of_one_person_does_not_stop_the_others(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = crm_settings(tmp_path, monkeypatch)
    first = seed(settings, "ayse")
    second = seed(settings, "veli")
    enqueue(settings, first, "activity", activity(first))
    enqueue(settings, second, "activity", activity(second))
    crm = FakeCrm()

    class Odd(FakeTransport):
        async def request(self, method: str, path: str, body: Any = None) -> Any:
            if body and body.get("external_id") == str(first):
                raise RuntimeError("surprise")
            return await super().request(method, path, body)

    report = run_round(settings, Odd(crm))

    assert str(second) in crm.candidates and str(first) not in crm.candidates
    assert report.sent == 1 and report.retried == 1
    assert [row.user_id for row in due(settings, later(86_400))] == [first]


# === BV-02 (the part without K-F5-2): withdrawal cleans the waiting rows ==============


def test_withdrawing_the_consent_removes_the_waiting_rows_but_keeps_erase_and_withdrawals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = crm_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        put_ok(client, match, MARKETING, {"allow": True})
        put_ok(client, match, CAREER, {"status": "seeking"})
        put_ok(client, match, MARKETING, {"allow": False})
        assert len(outbox(tmp_path)) == 3
        done = client.delete(CONSENT, headers=match.headers)
        assert done.status_code == 200, done.text

    assert [(row["action"], row["body"]) for row in outbox(tmp_path)] == [
        ("consent", {"allow": False})
    ]




# === F5-AC-23 (K-F5-2 = B): a withdrawal stops the new events, the CRM keeps the past ==


def test_a_withdrawal_does_not_erase_the_candidate_but_the_account_deletion_still_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = crm_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        set_ref_for_app(tmp_path, match, "cand-1")
        done = client.delete(CONSENT, headers=match.headers)
        assert done.status_code == 200, done.text
        put_ok(client, match, CAREER, {"status": "seeking"})
        assert outbox(tmp_path) == []  # neither an erase nor anything new
        assert crm_ref(tmp_path, match.user_id) == "cand-1"  # the erase of the account needs it

        gone = client.delete("/api/v1/users/me", headers=match.headers)
        assert gone.status_code == 204, gone.text

    assert [row["action"] for row in outbox(tmp_path)] == ["erase"]
