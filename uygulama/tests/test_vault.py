"""The vault: a CV and one alert kept in an account, sealed; opt-in, one of each, removable, erased
with the account; and the nightly run is cheap and never runs one alert twice (no network).
"""

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text

from app.core.vault import (
    AlertLimitReachedError,
    VaultNotConfiguredError,
    VaultUnreadableError,
)
from app.db.models import User
from app.db.repositories import VaultRepository
from app.schemas.vault import AlertSettings
from app.services.alerts.scheduler import seconds_until_next_round
from app.services.jobs.http import HttpResponse
from app.services.vault import Sealer, VaultService
from tests.db_helpers import fresh_database
from tests.match_helpers import cv_json
from tests.optimization_samples import sample_cv
from tests.test_jobs import KEY, FakeHttp, job, job_app, listed, ok  # noqa: F401

pytestmark = pytest.mark.anyio

VAULT_KEY = "_BHXQVih13E0qlcbjtfAwYUBUw8OYUll9kK5kEwuM9s="
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
DAY = timedelta(days=1)


# === sealing ============================================================================


def test_what_is_sealed_is_not_readable_and_opens_with_the_same_key_only() -> None:
    sealer = Sealer(VAULT_KEY)
    token = sealer.seal(b"Ayse Yilmaz, Backend Developer")

    assert b"Ayse" not in token and sealer.unseal(token) == b"Ayse Yilmaz, Backend Developer"
    other = Sealer("9sGkzvdxsUbuAWGgpJAVPmbQe9bY9y4iFAdUQfOmJQ8=")
    with pytest.raises(VaultUnreadableError):
        other.unseal(token)


def test_a_key_that_is_not_a_key_is_a_configuration_fault() -> None:
    with pytest.raises(VaultNotConfiguredError):
        Sealer("not-a-key")


# === the service on a real (in-memory) database ==========================================


async def _user(session: Any) -> uuid.UUID:
    user = User(id=uuid.uuid4())
    session.add(user)
    await session.flush()
    return user.id


def _service(
    session: Any, *, key: str | None = VAULT_KEY, clock: Any = lambda: NOW
) -> VaultService:
    return VaultService(VaultRepository(session), Sealer(key) if key else None, clock=clock)


async def test_the_cv_is_kept_sealed_replaced_and_deleted() -> None:
    async with fresh_database() as database, database.session() as session:
        uid = await _user(session)
        vault = _service(session)

        assert (await vault.cv_status(uid)).saved is False
        await vault.save_cv(uid, sample_cv())
        await vault.save_cv(uid, sample_cv())  # one per account: replaced, not added

        raw = (await session.execute(text("SELECT sealed FROM vault_items"))).all()
        assert len(raw) == 1 and str(sample_cv().contact.full_name).encode() not in raw[0][0]
        assert (await vault.load_cv(uid)) == sample_cv()
        assert await vault.delete_cv(uid) is True and (await vault.cv_status(uid)).saved is False


async def test_nothing_can_be_kept_without_a_key() -> None:
    async with fresh_database() as database, database.session() as session:
        uid = await _user(session)
        with pytest.raises(VaultNotConfiguredError):
            await _service(session, key=None).save_cv(uid, sample_cv())


def _at(hour: int, day: int = 5) -> datetime:
    """A moment on the Turkish clock (UTC+3), as UTC."""
    return datetime(2026, 12, day, hour, 0, tzinfo=timezone(timedelta(hours=3))).astimezone(
        timezone.utc
    )


async def test_an_alert_is_due_at_the_chosen_hour_and_a_claim_is_taken_once() -> None:
    # NOW is 15:00 in Turkey. The person chose 02:00 and 17:00.
    async with fresh_database() as database, database.session() as session:
        uid = await _user(session)
        vault = _service(session)

        view = await vault.save_alert(uid, AlertSettings(focus="veri bilimci", hours=[17, 2]))
        assert view.settings.hours == [2, 17]
        assert view.next_run_at is not None
        assert view.next_run_at.replace(tzinfo=timezone.utc) == _at(17)
        assert await vault.due_user_ids(10) == []  # not yet: saving buys no search

        at_five = _service(session, clock=lambda: _at(17))
        assert await at_five.due_user_ids(10) == [uid]
        assert await at_five.claim(uid, [2, 17]) is True
        assert await at_five.claim(uid, [2, 17]) is False  # a second process cannot take it
        stored = (await at_five.get_alert(uid)).next_run_at
        assert stored is not None and stored.replace(tzinfo=timezone.utc) == _at(2, 6)


async def test_a_switched_off_alert_is_never_due() -> None:
    async with fresh_database() as database, database.session() as session:
        uid = await _user(session)
        vault = _service(session)

        await vault.save_alert(uid, AlertSettings(enabled=False))

        assert await vault.due_user_ids(10) == []


async def test_erasing_the_account_removes_what_it_kept() -> None:
    from app.db.repositories import UserRepository

    async with fresh_database() as database, database.session() as session:
        uid = await _user(session)
        vault = _service(session)
        await vault.save_cv(uid, sample_cv())
        await vault.save_alert(uid, AlertSettings())

        erased = await UserRepository(session).erase(uid)

        assert erased is not None and erased.vault_items == 2
        assert (await session.execute(text("SELECT count(*) FROM vault_items"))).scalar() == 0


# === the night =========================================================================


def test_a_round_is_at_the_next_full_hour() -> None:
    assert seconds_until_next_round(datetime(2026, 12, 5, 22, 30, tzinfo=timezone.utc)) == 1800
    assert seconds_until_next_round(datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc)) == 3600


# === the routes ========================================================================


MAIL = {"email_consent": True}


def vault_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    http: FakeHttp,
    address: str | None = "a@b.co",
) -> Any:
    from app.api.dependencies import get_mailer

    match = job_app(
        tmp_path, monkeypatch, http,
        vault_key=SecretStr(VAULT_KEY), public_base_url="https://hirelign.example",
    )  # fmt: skip
    match.app.dependency_overrides[get_mailer] = lambda: FakeMailer()
    if address:
        give_address(match, address)
    return match


def give_address(match: Any, address: str) -> None:
    """The account has proved an address (it is sealed in the vault, as at sign-up)."""
    from app.core.database import Database
    from app.db.repositories import VaultRepository
    from app.services.alerts.scheduler import vault_for

    async def go() -> None:
        database = Database(match.settings)
        try:
            async with database.session() as session:
                vault = vault_for(VaultRepository(session), match.settings)
                await vault.save_contact(match.user_id, address)
        finally:
            await database.dispose()

    asyncio.run(go())


def test_the_whole_flow_save_the_cv_set_an_alert_run_it_see_it_and_remove_both(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    http = FakeHttp(
        {"openai.com": listed(job(1), job(2)), "jobs.example.com": HttpResponse(200, b"")}
    )
    match = vault_app(tmp_path, monkeypatch, http)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        h = match.headers
        assert client.get("/api/v1/vault/cv/status", headers=h).json()["saved"] is False
        assert client.put("/api/v1/vault/cv", json=cv_json(), headers=h).json()["saved"] is True
        assert client.get("/api/v1/vault/cv/status", headers=h).json()["saved"] is True
        assert client.get("/api/v1/vault/cv", headers=h).json()["contact"] == cv_json()["contact"]

        alert = client.put(
            "/api/v1/vault/alert", json={"focus": "backend", "min_score": 50} | MAIL, headers=h
        )
        assert alert.status_code == 200 and alert.json()["matches"] == []

        ran = client.post("/api/v1/vault/alert/run", headers=h)
        assert ran.status_code == 200 and ran.headers["cache-control"] == "no-store"
        found = ran.json()
        assert found["last_status"] == "ok" and found["new_count"] == len(found["matches"]) > 0

        assert found["manual_left"] == 2 and found["hours_limit"] == 3
        for _ in range(2):  # free plan: three presses of "search now" in 24 hours
            assert client.post("/api/v1/vault/alert/run", headers=h).status_code == 200
        too_soon = client.post("/api/v1/vault/alert/run", headers=h)
        assert too_soon.status_code == 429 and too_soon.json()["code"] == "alert_limit_reached"
        assert client.post("/api/v1/vault/alert/seen", headers=h).json()["new_count"] == 0

        assert client.delete("/api/v1/users/me/saved-cv", headers=h).status_code == 204
        assert client.get("/api/v1/vault/cv", headers=h).status_code == 404
        assert client.delete("/api/v1/users/me/alert", headers=h).status_code == 204
        assert client.get("/api/v1/vault/alert", headers=h).status_code == 404


def test_without_a_vault_key_nothing_is_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = job_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        response = client.put("/api/v1/vault/cv", json=cv_json(), headers=match.headers)

    assert response.status_code == 503 and response.json()["code"] == "vault_not_configured"


def test_an_alert_without_a_saved_cv_says_so_and_costs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    http = FakeHttp({})
    match = vault_app(tmp_path, monkeypatch, http)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        client.put("/api/v1/vault/alert", json=MAIL, headers=match.headers)
        body = client.post("/api/v1/vault/alert/run", headers=match.headers).json()

    assert body["last_status"] == "no_cv" and http.requests == []


def make_due(match: Any) -> None:
    """Move the alert's moment into the past, as if its chosen hour had come."""
    from app.core.database import Database

    async def go() -> None:
        database = Database(match.settings)
        try:
            async with database.session() as session:
                await session.execute(
                    text("UPDATE vault_items SET due_at = :past WHERE kind = 'alert'"),
                    {"past": NOW - DAY},
                )
                await session.commit()
        finally:
            await database.dispose()

    asyncio.run(go())


def test_the_night_searches_what_is_due_once_and_counts_it_in_the_usage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.database import Database
    from app.services.alerts import AlertRuntime, run_due

    http = FakeHttp({"openai.com": listed(job(1)), "jobs.example.com": HttpResponse(200, b"")})
    match = vault_app(tmp_path, monkeypatch, http)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        client.put("/api/v1/vault/cv", json=cv_json(), headers=match.headers)
        client.put("/api/v1/vault/alert", json={"min_score": 0} | MAIL, headers=match.headers)
    make_due(match)  # the chosen hour has come
    database = Database(match.settings)
    runtime = AlertRuntime(database, match.settings, match.llm, match.embeddings, http)

    async def night() -> list[int]:
        try:
            return [await run_due(runtime), await run_due(runtime)]
        finally:
            await database.dispose()

    assert asyncio.run(night()) == [1, 0]  # the second time its next hour is not yet here

    with TestClient(match.app, raise_server_exceptions=False) as client:
        alert = client.get("/api/v1/vault/alert", headers=match.headers).json()
        usage = client.get("/api/v1/usage/me", headers=match.headers)
    assert alert["last_status"] == "ok" and len(alert["matches"]) == 1
    assert usage.status_code == 200 and usage.json()["tokens_used"] > 0


# === the plans, the e-mail, and the way out ===============================================

from app.schemas.jobs import JobListing  # noqa: E402
from app.schemas.vault import AlertState  # noqa: E402
from app.services.alerts import manual_runs_per_day, next_slot, runs_per_day  # noqa: E402
from app.services.alerts.matches import merge  # noqa: E402
from app.services.alerts.unsubscribe import make_token, read_token  # noqa: E402
from app.services.mail import alert_email  # noqa: E402


def test_the_free_plan_chooses_three_hours_and_any_other_plan_is_paid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = job_app(tmp_path, monkeypatch, FakeHttp({})).settings

    assert (runs_per_day(settings, "free"), runs_per_day(settings, "pro")) == (3, 5)
    assert (manual_runs_per_day(settings, "free"), manual_runs_per_day(settings, "pro")) == (3, 5)


def test_the_next_hour_is_counted_on_the_turkish_clock_and_never_the_same_moment() -> None:
    assert next_slot([3], _at(2)) == _at(3)
    assert next_slot([3], _at(3)) == _at(3, 6)  # at the hour itself the next one is tomorrow's
    assert next_slot([22, 4, 2], _at(5)) == _at(22)
    assert next_slot([22, 4, 2], _at(23)) == _at(2, 6)
    assert next_slot([0], datetime(2026, 12, 5, 20, 59, tzinfo=timezone.utc)) == _at(0, 6)


def test_the_hours_are_zero_to_twenty_three_once_each_and_sorted() -> None:
    assert AlertSettings(hours=[5, 2, 2]).hours == [2, 5]
    assert AlertSettings().search_hours == [3]  # an alert that chose none searches at 03:00
    for bad in ([24], [-1], [1, 2, 3, 4, 5, 6]):
        with pytest.raises(ValueError):
            AlertSettings(hours=bad)


async def test_saving_the_alert_again_does_not_buy_a_search_before_the_next_hour() -> None:
    async with fresh_database() as database, database.session() as session:
        uid = await _user(session)
        vault = _service(session)
        await vault.save_alert(uid, AlertSettings(hours=[2]))

        again = await vault.save_alert(uid, AlertSettings(min_score=10, hours=[2]))

        assert again.next_run_at is not None
        assert again.next_run_at.replace(tzinfo=timezone.utc) == _at(2, 6)
        assert await vault.due_user_ids(10) == []


async def test_search_now_is_counted_in_the_last_24_hours_and_is_apart_from_the_hours() -> None:
    async with fresh_database() as database, database.session() as session:
        uid = await _user(session)
        vault = _service(session)
        view = await vault.save_alert(uid, AlertSettings(hours=[2]))
        state = AlertState(**view.model_dump(include=set(AlertState.model_fields)))

        for _ in range(3):
            state = vault.with_manual_run(state)
        await vault.store_run(uid, state)
        used = await vault.get_alert(uid)

        assert vault.manual_runs_left(used, 3) == 0
        with pytest.raises(AlertLimitReachedError):
            vault.check_may_run(used, 3)
        assert used.next_run_at is not None  # pressing it did not move the chosen hour
        assert used.next_run_at.replace(tzinfo=timezone.utc) == _at(2, 6)
        later = _service(session, clock=lambda: NOW + DAY + timedelta(minutes=1))
        later.check_may_run(used, 3)  # a day later they are free again


def listing(n: int, score: int | None) -> JobListing:
    return JobListing(
        title=f"Job {n}", url=f"https://jobs.example.com/{n}", source="web_search",
        link_status="ok", score=score,
    )  # fmt: skip


def test_a_run_keeps_only_new_listings_that_reach_the_minimum() -> None:
    state = AlertState(settings=AlertSettings(min_score=60))
    first = merge(state, [listing(1, 80), listing(2, 50), listing(3, None)], NOW, keep=30)
    again = merge(first, [listing(1, 80), listing(4, 90)], NOW + DAY, keep=30)

    assert [m.url[-1] for m in first.matches] == ["1"]
    assert [m.url[-1] for m in again.matches] == ["4", "1"]  # 1 is not told twice


def test_the_alert_mails_only_with_the_tick_and_while_it_is_on() -> None:
    assert AlertSettings(email_consent=True).wants_email
    assert not AlertSettings().wants_email  # no tick, no e-mail
    assert not AlertSettings(email_consent=True, enabled=False).wants_email


def test_the_message_lists_the_best_new_listings_and_the_way_out() -> None:
    matches = merge(
        AlertState(settings=AlertSettings(min_score=0)),
        [listing(n, 50 + n) for n in range(1, 8)], NOW, keep=30,
    ).matches  # fmt: skip

    subject, body = alert_email(matches, "https://x.example/stop?token=t")

    assert subject == "Hirelign: 7 yeni ilan" and "jobs.example.com/7" in body
    assert "jobs.example.com/1\n" not in body and "2 ilan daha" in body
    assert "https://x.example/stop?token=t" in body


def test_the_stop_link_works_without_signing_in_and_a_forged_one_does_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    secret = match.settings.jwt_secret.get_secret_value()
    with TestClient(match.app, raise_server_exceptions=False) as client:
        client.put("/api/v1/vault/alert", json=MAIL, headers=match.headers)
        forged = client.get("/api/v1/unsubscribe", params={"token": "x.y.z"})
        other = make_token("another-secret-another-secret-0000", match.user_id)
        wrong_key = client.get("/api/v1/unsubscribe", params={"token": other})
        ok_link = client.get(
            "/api/v1/unsubscribe", params={"token": make_token(secret, match.user_id)}
        )
        alert = client.get("/api/v1/vault/alert", headers=match.headers).json()

    assert forged.status_code == 400 and wrong_key.status_code == 400
    assert ok_link.status_code == 200 and "göndermeyeceğiz" in ok_link.text
    assert alert["settings"]["email_consent"] is False
    assert alert["settings"]["enabled"] is False and alert["next_run_at"] is None
    assert read_token(secret, "garbage") is None


class FakeMailer:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.alert: dict[str, Any] = {}

    async def send(
        self, to: str, subject: str, body: str, *, unsubscribe_url: str | None = None
    ) -> None:
        self.sent.append((to, subject, unsubscribe_url or ""))


def _night_with_mail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings_body: dict[str, Any]
) -> FakeMailer:
    from app.core.database import Database
    from app.services.alerts import AlertRuntime, run_due

    http = FakeHttp({"openai.com": listed(job(1)), "jobs.example.com": HttpResponse(200, b"")})
    match = vault_app(tmp_path, monkeypatch, http)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        client.put("/api/v1/vault/cv", json=cv_json(), headers=match.headers)
        client.put("/api/v1/vault/alert", json=settings_body, headers=match.headers)
    make_due(match)
    database = Database(match.settings)
    mailer = FakeMailer()
    runtime = AlertRuntime(database, match.settings, match.llm, match.embeddings, http, mailer)

    async def go() -> None:
        try:
            await run_due(runtime)
        finally:
            await database.dispose()

    asyncio.run(go())
    with TestClient(match.app, raise_server_exceptions=False) as client:
        mailer.alert = client.get("/api/v1/vault/alert", headers=match.headers).json()
    return mailer


def test_the_scheduled_run_mails_the_new_listings_and_the_app_does_not_list_them_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mailer = _night_with_mail(tmp_path, monkeypatch, {"min_score": 0} | MAIL)

    assert [(to, subject) for to, subject, _ in mailer.sent] == [
        ("a@b.co", "Hirelign: 1 yeni ilan")
    ]
    assert mailer.sent[0][2].startswith("https://hirelign.example/api/v1/unsubscribe?token=")
    alert = mailer.alert
    assert alert["last_sent"] == 1 and alert["last_status"] == "ok"
    assert [m["mailed"] for m in alert["matches"]] == [True] and alert["new_count"] == 0


def test_an_alert_needs_the_address_and_the_tick_and_a_server_that_can_send(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api.dependencies import get_mailer

    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        h = match.headers
        bare = client.put("/api/v1/vault/alert", json={}, headers=h)
        untick = client.put("/api/v1/vault/alert", json={"email_consent": False}, headers=h)
        off = client.put("/api/v1/vault/alert", json={"enabled": False}, headers=h)
        match.app.dependency_overrides[get_mailer] = lambda: None
        no_mail = client.put("/api/v1/vault/alert", json=MAIL, headers=h)

    (tmp_path / "x").mkdir()
    stranger = vault_app(tmp_path / "x", monkeypatch, FakeHttp({}), address=None)
    with TestClient(stranger.app, raise_server_exceptions=False) as client:
        no_address = client.put("/api/v1/vault/alert", json=MAIL, headers=stranger.headers)

    assert bare.status_code == untick.status_code == no_address.status_code == 422
    assert bare.json()["code"] == "alert_needs_email" and off.status_code == 200
    assert no_mail.status_code == 503 and no_mail.json()["code"] == "mail_not_configured"


def test_the_free_plan_takes_three_hours_and_refuses_a_fourth(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        h = match.headers
        ok = client.put("/api/v1/vault/alert", json={"hours": [4, 2, 3]} | MAIL, headers=h)
        four = client.put("/api/v1/vault/alert", json={"hours": [1, 2, 3, 4]} | MAIL, headers=h)
        bad = client.put("/api/v1/vault/alert", json={"hours": [25]} | MAIL, headers=h)

    assert ok.status_code == 200 and ok.json()["settings"]["hours"] == [2, 3, 4]
    assert four.status_code == 422 and four.json()["code"] == "alert_hours_limit"
    assert bad.status_code == 422


def test_an_alert_that_chose_no_hour_is_searched_at_three_in_the_morning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        view = client.put("/api/v1/vault/alert", json=MAIL, headers=match.headers).json()

    assert view["settings"]["hours"] == []
    assert "T00:00:00" in view["next_run_at"]  # 03:00 in Turkey is 00:00 UTC
