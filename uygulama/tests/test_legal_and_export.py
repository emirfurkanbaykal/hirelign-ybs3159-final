"""The last legal pieces: the facts of the privacy notice and the copy of a person's data."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from tests.match_helpers import cv_json, make_match_app
from tests.test_jobs import FakeHttp
from tests.test_vault import MAIL, vault_app

SECRETS = ("password_hash", "key_hash", "login_hash", "$2b$", "gAAAAA")  # gAAAAA: a Fernet token


# === GET /api/v1/legal ================================================================


def test_the_notice_facts_are_open_and_say_when_the_controller_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        body = client.get("/api/v1/legal").json()  # no token: shown before signing in

    assert body["configured"] is False and body["data_controller_name"] is None
    assert body["policy_version"] == match.settings.privacy_policy_version
    assert body["stores_cv_text"] is False and body["usage_log_retention_days"] == 90
    assert [p["name"] for p in body["processors"]] == ["OpenAI"]
    assert body["processors"][0]["country"] == "United States"


def test_the_notice_facts_come_from_the_settings_of_the_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(
        tmp_path,
        monkeypatch,
        data_controller_name="Hirelign Ekibi",
        data_controller_contact="kvkk@example.com",
        smtp_host="smtp.example.com",
    )
    with TestClient(match.app) as client:
        body = client.get("/api/v1/legal").json()

    assert body["configured"] is True
    assert body["data_controller_name"] == "Hirelign Ekibi"
    assert body["data_controller_contact"] == "kvkk@example.com"
    assert len(body["processors"]) == 2  # the mail provider is named once mail is set up


def _production(**changes: object) -> Settings:
    values: dict[str, object] = {
        "environment": "production",
        "cors_allowed_origins": ["https://hirelign.example"],
        "llm_zdr_confirmed": True,
        "auth_secret_key": "q7Jk2mZp9xV4nL8wR3tY6uB1cE5hG0aSdF7jK2mZp9xV4nL8wR3tY6uB1cE5hG0a",
        "data_controller_name": "Hirelign Ekibi",
        "data_controller_contact": "kvkk@example.com",
    }
    return Settings(_env_file=None, **(values | changes))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "missing",
    [
        {"data_controller_name": None},
        {"data_controller_contact": None},
        {"data_controller_name": "   "},
    ],
)
def test_production_refuses_to_start_without_naming_the_data_controller(
    missing: dict[str, object],
) -> None:
    with pytest.raises(ValidationError, match="DATA_CONTROLLER_NAME"):
        _production(**missing)


def test_production_starts_when_the_data_controller_is_named() -> None:
    settings = _production(data_controller_name="  Hirelign Ekibi  ")

    assert settings.data_controller_name == "Hirelign Ekibi"


# === GET /api/v1/users/me/export ======================================================


def test_the_copy_holds_the_account_its_usage_and_what_the_person_chose_to_keep(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        h = match.headers
        client.put("/api/v1/vault/cv", json=cv_json(), headers=h)
        client.put("/api/v1/vault/alert", json={"focus": "backend"} | MAIL, headers=h)
        response = client.get("/api/v1/users/me/export", headers=h)

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert "attachment" in response.headers["content-disposition"]
    body = response.json()
    assert body["account"]["id"] == str(match.user_id)
    assert body["account"]["email"] == "a@b.co" and body["account"]["username"] is None
    assert body["account"]["consent_policy_version"] is not None
    assert body["saved_cv"]["contact"] == cv_json()["contact"]
    assert body["job_alert"]["settings"]["focus"] == "backend"
    assert body["sealed_items_readable"] is True and "not kept" in body["note"]
    text = json.dumps(body)
    assert not [secret for secret in SECRETS if secret in text]


def test_without_a_vault_key_the_copy_says_the_sealed_part_cannot_be_opened_here(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        body = client.get("/api/v1/users/me/export", headers=match.headers).json()

    assert body["sealed_items_readable"] is False
    assert body["saved_cv"] is None and body["job_alert"] is None
    assert body["account"]["username"] == "ayse"


def test_the_copy_needs_a_token_and_never_waits_for_a_consent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, consent=False)
    with TestClient(match.app) as client:
        anonymous = client.get("/api/v1/users/me/export")
        mine = client.get("/api/v1/users/me/export", headers=match.headers)

    assert anonymous.status_code == 401
    assert mine.status_code == 200 and mine.json()["account"]["consent_policy_version"] is None


# === GET /api/v1/users/me (the profile page) ==========================================


def test_the_profile_shows_the_address_and_how_the_account_signs_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        client.put("/api/v1/vault/alert", json={"focus": "backend"} | MAIL, headers=match.headers)
        response = client.get("/api/v1/users/me", headers=match.headers)

    body = response.json()
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert body["email"] == "a@b.co" and body["has_password"] is True
    assert body["email_readable"] is True and body["plan"] == "free"
    assert not [secret for secret in SECRETS if secret in json.dumps(body)]


def test_the_profile_needs_a_token_but_no_consent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, consent=False)
    with TestClient(match.app) as client:
        anonymous = client.get("/api/v1/users/me")
        mine = client.get("/api/v1/users/me", headers=match.headers)

    assert anonymous.status_code == 401
    assert mine.status_code == 200
    assert mine.json()["username"] == "ayse" and mine.json()["email_readable"] is False
