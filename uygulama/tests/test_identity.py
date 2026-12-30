"""Accounts with an e-mail address or Google: proof of the address, no guessing who has an
account, single-use reset links, limits on tries, and Google tokens checked (no network).
"""

import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.dependencies import get_google_verifier, get_mailer
from app.core.addresses import login_hash, login_key, normalize
from app.core.exceptions import GoogleSignInError
from app.core.ratelimit import RateLimiter
from app.core.security import make_purpose_token, read_purpose_token, verify_google_id_token
from tests.match_helpers import make_match_app

VAULT_KEY = "_BHXQVih13E0qlcbjtfAwYUBUw8OYUll9kK5kEwuM9s="
BASE = "https://hirelign.example"
PASSWORD = "correct horse battery 7"
SIGNUP, LOGIN, VERIFY, FORGOT, RESET, GOOGLE, RESEND = (
    f"/api/v1/auth/{name}"
    for name in ("signup", "login", "verify", "forgot", "reset", "google", "resend")
)


class Outbox:
    """The mailer of the tests: keeps what would have been sent."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    async def send(
        self, to: str, subject: str, body: str, *, unsubscribe_url: str | None = None
    ) -> None:
        self.sent.append((to, subject, body))

    def link(self, n: int = -1) -> str:
        return re.search(r"https://\S+", self.sent[n][2]).group(0)  # type: ignore[union-attr]

    def path(self, n: int = -1) -> str:
        return self.link(n).removeprefix(BASE)


class FakeGoogle:
    def __init__(self) -> None:
        self.answers: dict[str, str] = {}

    async def verified_address(self, token: str) -> str:
        if token not in self.answers:
            raise GoogleSignInError
        return self.answers[token]


def site(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **settings: Any
) -> tuple[Any, Outbox, FakeGoogle]:
    wanted: dict[str, Any] = {
        "vault_key": SecretStr(VAULT_KEY),
        "email_signup_enabled": True,
        "public_base_url": BASE,
        "google_client_id": "client-123.apps.googleusercontent.com",
    }
    match = make_match_app(tmp_path, monkeypatch, None, **(wanted | settings))
    outbox, google = Outbox(), FakeGoogle()
    match.app.dependency_overrides[get_mailer] = lambda: outbox
    match.app.dependency_overrides[get_google_verifier] = lambda: google
    return match, outbox, google


def login(client: TestClient, email: str, password: str = PASSWORD) -> Any:
    return client.post(LOGIN, data={"username": email, "password": password})


# === sign up, prove the address, sign in ===================================================


def test_an_account_works_only_after_the_address_is_proved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match, outbox, _ = site(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        made = client.post(SIGNUP, json={"email": " Ayse@Example.COM ", "password": PASSWORD})
        before = login(client, "ayse@example.com")
        page = client.get(outbox.path())
        after = login(client, "AYSE@example.com")
        me = client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {after.json()['access_token']}"}
        )

    assert made.status_code == 202 and made.json() == {"status": "check_your_mail"}
    assert outbox.sent[0][0] == "ayse@example.com" and "/api/v1/auth/verify?token=" in outbox.link(
        0
    )
    assert before.status_code == 403 and before.json()["code"] == "email_not_verified"
    assert page.status_code == 200 and "doğrulandı" in page.text
    assert after.status_code == 200 and me.status_code == 200 and me.json()["plan"] == "free"


def test_a_wrong_password_and_an_unknown_address_get_the_same_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match, outbox, _ = site(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        client.post(SIGNUP, json={"email": "a@b.co", "password": PASSWORD})
        client.get(outbox.path())
        wrong = login(client, "a@b.co", "not the password 123")
        unknown = login(client, "nobody@b.co")

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["code"] == unknown.json()["code"] == "invalid_credentials"


def test_signing_up_again_says_nothing_about_an_account_that_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match, outbox, _ = site(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        client.post(SIGNUP, json={"email": "a@b.co", "password": PASSWORD})
        client.get(outbox.path())
        sent_before = len(outbox.sent)
        again = client.post(SIGNUP, json={"email": "a@b.co", "password": "another password 99"})
        old = login(client, "a@b.co")

    assert again.status_code == 202 and len(outbox.sent) == sent_before  # no mail, no change
    assert old.status_code == 200  # the first password still works


def test_a_bad_address_or_a_weak_password_is_refused_before_anything_is_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match, outbox, _ = site(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        bad_address = client.post(SIGNUP, json={"email": "nope", "password": PASSWORD})
        weak = client.post(SIGNUP, json={"email": "a@b.co", "password": "short"})

    assert bad_address.status_code == weak.status_code == 422 and outbox.sent == []


def test_it_is_closed_unless_the_installation_set_it_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match, outbox, _ = site(tmp_path, monkeypatch, email_signup_enabled=False)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        closed = client.post(SIGNUP, json={"email": "a@b.co", "password": PASSWORD})
        options = client.get("/api/v1/auth/config").json()

    assert closed.status_code == 403 and closed.json()["code"] == "signup_closed"
    # Google proves the address itself: it stays offered without the e-mail sign-up.
    assert options == {
        "email_signup": False,
        "google_client_id": "client-123.apps.googleusercontent.com",
    }
    assert outbox.sent == []


def test_without_a_vault_key_neither_way_is_offered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match, _, google = site(tmp_path, monkeypatch, vault_key=None)
    google.answers["good"] = "a@gmail.com"
    with TestClient(match.app, raise_server_exceptions=False) as client:
        options = client.get("/api/v1/auth/config").json()
        refused = client.post(GOOGLE, json={"credential": "good"})

    assert options == {"email_signup": False, "google_client_id": None}
    assert refused.status_code == 403 and refused.json()["code"] == "signup_closed"


def test_google_works_without_any_e_mail_set_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match, _, google = site(tmp_path, monkeypatch, email_signup_enabled=False)
    match.app.dependency_overrides[get_mailer] = lambda: None
    google.answers["good"] = "Ayse@Gmail.com"
    with TestClient(match.app, raise_server_exceptions=False) as client:
        signed_in = client.post(GOOGLE, json={"credential": "good"})
        options = client.get("/api/v1/auth/config").json()

    assert signed_in.status_code == 200 and signed_in.json()["access_token"]
    assert options["email_signup"] is False and options["google_client_id"]


def test_the_sign_in_screen_is_told_what_is_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match, _, _ = site(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        options = client.get("/api/v1/auth/config").json()

    assert options == {
        "email_signup": True,
        "google_client_id": "client-123.apps.googleusercontent.com",
    }


# === the forgotten password =================================================================


def test_a_reset_link_sets_a_new_password_once_and_cancels_the_old_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match, outbox, _ = site(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        client.post(SIGNUP, json={"email": "a@b.co", "password": PASSWORD})
        client.get(outbox.path())
        old_token = login(client, "a@b.co").json()["access_token"]
        time.sleep(1.1)  # tokens are dated to the second
        asked = client.post(FORGOT, json={"email": "a@b.co"})
        link_token = outbox.link().split("?reset=")[1]
        new_password = "a brand new password 55"
        done = client.post(RESET, json={"token": link_token, "new_password": new_password})
        again = client.post(RESET, json={"token": link_token, "new_password": "yet another one 66"})
        old_password = login(client, "a@b.co")
        new_login = login(client, "a@b.co", new_password)
        old_session = client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {old_token}"}
        )

    assert asked.status_code == 202 and done.status_code == 200 and "access_token" in done.json()
    assert again.status_code == 400 and again.json()["code"] == "invalid_link"  # once only
    assert old_password.status_code == 401 and new_login.status_code == 200
    assert old_session.status_code == 401  # the earlier sign-in stopped


def test_forgot_says_the_same_for_an_address_that_has_no_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match, outbox, _ = site(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        asked = client.post(FORGOT, json={"email": "nobody@b.co"})

    assert asked.status_code == 202 and outbox.sent == []


def test_a_forged_reset_link_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    match, _, _ = site(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        refused = client.post(RESET, json={"token": "x.y.z", "new_password": PASSWORD})

    assert refused.status_code == 400


# === Google ================================================================================


def test_google_makes_an_account_that_is_already_proved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match, _, google = site(tmp_path, monkeypatch)
    google.answers["good"] = "Ayse@Gmail.com"
    with TestClient(match.app, raise_server_exceptions=False) as client:
        first = client.post(GOOGLE, json={"credential": "good"})
        second = client.post(GOOGLE, json={"credential": "good"})
        forged = client.post(GOOGLE, json={"credential": "bad"})
        who = [
            client.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}
            )
            for r in (first, second)
        ]

    assert first.status_code == second.status_code == 200 and forged.status_code == 401
    assert who[0].json()["id"] == who[1].json()["id"]  # the same account both times


def test_google_proving_an_address_takes_the_password_away_from_an_unproved_signup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match, _, google = site(tmp_path, monkeypatch)
    google.answers["owner"] = "victim@b.co"
    with TestClient(match.app, raise_server_exceptions=False) as client:
        client.post(SIGNUP, json={"email": "victim@b.co", "password": PASSWORD})  # an attacker
        owner = client.post(GOOGLE, json={"credential": "owner"})
        attacker = login(client, "victim@b.co")

    assert owner.status_code == 200
    assert attacker.status_code == 401  # the attacker's password no longer opens the account


# === limits ================================================================================


def test_too_many_wrong_passwords_are_stopped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match, _, _ = site(tmp_path, monkeypatch, login_attempts_per_15min=3)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        answers = [login(client, "a@b.co", "wrong password 123").status_code for _ in range(5)]

    assert answers == [401, 401, 401, 429, 429]


def test_the_limiter_counts_per_key_and_forgets_after_the_window() -> None:
    now = [0.0]
    limiter = RateLimiter(2, 60, clock=lambda: now[0])

    assert [limiter.allow("a"), limiter.allow("a"), limiter.allow("a"), limiter.allow("b")] == [
        True, True, False, True,
    ]  # fmt: skip
    now[0] = 61
    assert limiter.allow("a") is True


# === the pieces ============================================================================


def test_an_address_is_tidied_and_hashed_so_it_cannot_be_read_back() -> None:
    key = login_key(VAULT_KEY)

    assert normalize("  Ayse@Example.com ") == "ayse@example.com"
    assert normalize("not an address") is None and normalize("a@b") is None
    assert login_hash(key, "a@b.co") == login_hash(key, "a@b.co") != login_hash(key, "c@b.co")
    assert "a@b.co" not in login_hash(key, "a@b.co") and len(login_hash(key, "a@b.co")) == 64
    assert login_hash(
        login_key("another-vault-key-0000000000000000000000="), "a@b.co"
    ) != login_hash(key, "a@b.co")


def test_a_purpose_token_is_for_one_purpose_one_account_and_one_state() -> None:
    import uuid

    user, secret = uuid.uuid4(), "s" * 40
    token = make_purpose_token(secret, "reset", user, timedelta(hours=1), bind="v1")

    assert read_purpose_token(secret, "reset", token, bind="v1") == user
    assert read_purpose_token(secret, "reset", token, bind="v2") is None  # the state changed
    assert read_purpose_token(secret, "verify", token) is None  # another purpose
    assert read_purpose_token("t" * 40, "reset", token) is None  # another key
    expired = make_purpose_token(
        secret, "reset", user, timedelta(hours=1), datetime.now(timezone.utc) - timedelta(days=1)
    )
    assert read_purpose_token(secret, "reset", expired) is None


def _google_token(private: Any, **changes: Any) -> str:
    claims = {
        "iss": "https://accounts.google.com",
        "aud": "client-123",
        "sub": "1234567890",
        "email": "a@gmail.com",
        "email_verified": True,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    } | changes
    return jwt.encode(
        {k: v for k, v in claims.items() if v is not None}, private, algorithm="RS256"
    )


def test_a_google_token_is_good_only_for_this_application_and_when_google_vouches() -> None:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = private.public_key()

    def check(token: str) -> Any:
        return verify_google_id_token(token, "client-123", lambda _t: public)

    good = check(_google_token(private))
    assert good is not None and good["email"] == "a@gmail.com"
    assert check(_google_token(private, aud="someone-elses-client")) is None
    assert check(_google_token(private, iss="https://evil.example")) is None
    assert check(_google_token(private, email_verified=False)) is None
    assert (
        check(_google_token(private, exp=datetime.now(timezone.utc) - timedelta(minutes=1))) is None
    )
    assert check(_google_token(other)) is None  # not signed by Google's key
    assert check("garbage") is None
