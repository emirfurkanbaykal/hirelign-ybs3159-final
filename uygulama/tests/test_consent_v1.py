"""F1 (kırmızı iskelet): the three boxes of consent, and taking the explicit consent back.

Box (a) explicit consent and box (b) transfer abroad are mandatory; (c) marketing is separate and
off by default (E7). Taking (a) back wipes the CV data; the contact and the marketing choice stay.
"""

import sqlite3
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.evidence_helpers import (
    CONSENT,
    SAVED_CV,
    VAULT_KEY,
    make_bank,
    make_evidence_app,
    vault_kinds,
)
from tests.test_auth_api import auth_settings, bearer, seed, token_for
from tests.test_consent_api import consent_in_db

MARKETING = "/api/v1/consent/me/marketing"


def test_consent_requires_both_mandatory_boxes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    headers = bearer(token_for(seed(settings, "ayse", consent=False)))
    version = settings.privacy_policy_version
    both = {"policy_version": version, "explicit_consent": True, "abroad_transfer": True}

    with TestClient(create_app(settings)) as client:
        refused = [
            client.put(CONSENT, json=body, headers=headers)
            for body in (
                {"policy_version": version},  # neither box
                {k: v for k, v in both.items() if k != "abroad_transfer"},
                {k: v for k, v in both.items() if k != "explicit_consent"},
                both | {"abroad_transfer": False},
                both | {"explicit_consent": False},
            )
        ]
        recorded_after_refusals = consent_in_db(tmp_path)
        accepted = client.put(CONSENT, json=both | {"marketing_opt_in": False}, headers=headers)

    assert [r.status_code for r in refused] == [422] * 5
    assert recorded_after_refusals == (None, None)  # nothing was recorded
    assert accepted.status_code == 200 and accepted.json()["consent_required"] is False


def seed_vault_items(folder: Path, user_id: uuid.UUID, kinds: tuple[str, ...]) -> None:
    from app.services.vault import Sealer

    sealer = Sealer(VAULT_KEY)
    with sqlite3.connect(folder / "app.db") as connection:
        for kind in kinds:
            connection.execute(
                "INSERT INTO vault_items (id, user_id, kind, sealed) VALUES (?, ?, ?, ?)",
                (uuid.uuid4().hex, user_id.hex, kind, sealer.seal(f"{kind}-of-can".encode())),
            )


def test_withdrawal_wipes_cv_data_keeps_contact_and_marketing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    seed_vault_items(tmp_path, match.user_id, ("alert", "jobs", "contact"))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)  # the saved CV, through the real route
        seed_vault_items(tmp_path, match.user_id, ("evidence",))  # left by an earlier version
        marketing_on = client.put(MARKETING, json={"allow": True}, headers=match.headers)
        assert marketing_on.status_code == 200, marketing_on.text
        assert vault_kinds(tmp_path, match.user_id) == [
            "alert", "contact", "evidence", "jobs", "profile",
        ]  # fmt: skip

        withdrawn = client.delete(CONSENT, headers=match.headers)
        status = client.get(CONSENT, headers=match.headers)
        reading = client.get(SAVED_CV, headers=match.headers)

    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["consent_required"] is True
    assert consent_in_db(tmp_path, "ayse") == (None, None)
    assert vault_kinds(tmp_path, match.user_id) == ["contact"]  # the way to sign in stays
    assert status.json()["marketing_opt_in"] is True  # the marketing choice is separate (E7)
    assert reading.status_code == 403 and reading.json()["code"] == "consent_required"


def test_marketing_toggle_is_independent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        before = client.get(CONSENT, headers=match.headers).json()
        on = client.put(MARKETING, json={"allow": True}, headers=match.headers)
        after = client.get(CONSENT, headers=match.headers).json()

    assert before["marketing_opt_in"] is False and before["marketing_changed_at"] is None
    assert on.status_code == 200
    assert after["marketing_opt_in"] is True and after["marketing_changed_at"] is not None
    for key in ("accepted_policy_version", "accepted_at", "consent_required"):
        assert after[key] == before[key]  # the explicit consent did not move


def test_withdrawal_and_marketing_do_not_touch_each_other(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        withdrawn = client.delete(CONSENT, headers=match.headers).json()
        status_after_withdrawal = client.get(CONSENT, headers=match.headers).json()
        client.put(MARKETING, json={"allow": True}, headers=match.headers)
        still_withdrawn = client.get(CONSENT, headers=match.headers).json()
        off = client.put(MARKETING, json={"allow": False}, headers=match.headers).json()

    assert withdrawn["consent_required"] is True
    assert status_after_withdrawal["marketing_opt_in"] is False  # withdrawing does not switch it on
    assert still_withdrawn["consent_required"] is True  # marketing does not give consent back
    assert off["consent_required"] is True and off["marketing_opt_in"] is False
