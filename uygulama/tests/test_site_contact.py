"""``POST /api/v1/site/contact`` (G10): passed on once, never stored, never logged."""

import logging

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from tests.crm_fake import ENGINE_KEY, FakeCrmServer, closed_port_url

URL = "/api/v1/site/contact"
FORM = {
    "name": "Deneme Ziyaretçi",
    "email": "ziyaretci@ornek.test",
    "title": "Kurgu başlık",
    "body": "Bu kurgusal bir mesajdır.",
    "privacy": True,
}


def app_for(settings: Settings, base_url: str | None, key: str = ENGINE_KEY) -> TestClient:
    data = settings.model_dump() | {
        "crm_base_url": base_url,
        "engine_key": key if base_url else None,
    }
    return TestClient(create_app(Settings.model_validate(data)))


def test_a_message_reaches_the_crm_with_the_key_and_only_the_receipt_comes_back(
    settings: Settings,
) -> None:
    with FakeCrmServer() as crm:
        answer = app_for(settings, crm.base_url).post(URL, json=FORM | {"allow": True})

        assert answer.status_code == 201
        assert answer.json() == {"receipt": "HL-000001"}  # no id of the CRM
        assert answer.headers["cache-control"] == "no-store"
        assert crm.crm.messages == [FORM | {"allow": True, "website": ""}]
        assert crm.crm.seen[0].headers["x-engine-key"] == ENGINE_KEY


def test_the_marketing_choice_is_no_unless_ticked(settings: Settings) -> None:
    with FakeCrmServer() as crm:
        app_for(settings, crm.base_url).post(URL, json=FORM)
        assert crm.crm.messages[0]["allow"] is False


@pytest.mark.parametrize(
    "change",
    [
        {"name": "A"},
        {"email": "adres-degil"},
        {"title": ""},
        {"body": "kısa"},
        {"body": "x" * 1401},
        {"privacy": False},
        {"website": "https://spam.example"},
        {"extra": 1},
    ],
)
def test_a_bad_form_or_a_filled_trap_is_refused_before_the_crm(
    settings: Settings, change: dict[str, object]
) -> None:
    with FakeCrmServer() as crm:
        answer = app_for(settings, crm.base_url).post(URL, json=FORM | change)
        assert answer.status_code == 422
        assert str(FORM["email"]) not in answer.text
        assert crm.crm.seen == []


def test_without_the_crm_it_says_so_and_nothing_is_kept(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    for base_url in (None, closed_port_url()):
        answer = app_for(settings, base_url).post(URL, json=FORM)
        assert answer.status_code == 503
        assert answer.json()["code"] == "contact_unavailable"
        assert "receipt" not in answer.json()
    with FakeCrmServer(key="another-key-not-a-secret-0000") as crm:  # the CRM refuses the key
        assert app_for(settings, crm.base_url).post(URL, json=FORM).status_code == 503
    for part in ("Deneme", "ziyaretci@", "Kurgu", "kurgusal", ENGINE_KEY):
        assert part not in caplog.text


def test_one_address_cannot_send_without_end(settings: Settings) -> None:
    with FakeCrmServer() as crm:
        client = app_for(settings, crm.base_url)
        codes = [client.post(URL, json=FORM).status_code for _ in range(6)]
        assert codes == [201] * 5 + [429]
        assert len(crm.crm.messages) == 5
