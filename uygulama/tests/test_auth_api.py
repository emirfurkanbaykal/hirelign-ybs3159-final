"""Authentication over HTTP: the login, the 401s, the user in the pipeline, registration."""

import asyncio
import logging
import uuid
from pathlib import Path
from typing import Annotated

import pytest
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.dependencies import get_current_user
from app.core.config import Settings
from app.core.database import Database
from app.core.security import TokenManager, utc_now
from app.main import create_app
from app.schemas.auth import CurrentUser
from app.services.auth import AuthService, build_auth_components
from tests.auth_helpers import KEY, PASSWORD, POLICY, token_config
from tests.test_db_app import UNREACHABLE, migrated, settings_for

LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"


def auth_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, registration: bool = False
) -> Settings:
    """A migrated SQLite database, a known signing key, the cheapest hash."""
    return migrated(tmp_path, monkeypatch).model_copy(
        update={
            "auth_secret_key": SecretStr(KEY),
            "auth_bcrypt_rounds": 4,
            "auth_registration_enabled": registration,
        }
    )


def seed(
    settings: Settings,
    username: str,
    password: str = PASSWORD,
    *,
    active: bool = True,
    consent: bool = True,
) -> uuid.UUID:
    """Open an account the way an operator does (registration may be closed).

    The account has accepted the policy in force, unless ``consent=False``: most tests are about
    something else and must not be stopped by the consent gate.
    """

    async def run() -> uuid.UUID:
        from app.db.repositories import UserRepository
        from app.schemas.accounts import UserUpdate
        from app.schemas.auth import RegisterRequest

        database = Database(settings)
        try:
            async with database.session() as session:
                components = build_auth_components(settings)
                users = UserRepository(session)
                service = AuthService(
                    users,
                    components.hasher,
                    components.tokens,
                    policy_version=components.policy_version,
                )
                account = await service.create_account(
                    RegisterRequest(username=username, password=SecretStr(password)),
                    consent_policy_version=settings.privacy_policy_version if consent else None,
                )
                if not active:
                    await users.update(account.id, UserUpdate(is_active=False))
                    await users.commit()
                return account.id
        finally:
            await database.dispose()

    return asyncio.run(run())


def sign_up(username: str, password: str, version: str = POLICY) -> dict[str, str]:
    """The body of a registration: a handle, a password and the policy version accepted."""
    return {"username": username, "password": password, "consent_policy_version": version}


def log_in(client: TestClient, username: str = "ayse", password: str = PASSWORD) -> str:
    response = client.post(LOGIN, data={"username": username, "password": password})
    assert response.status_code == 200, response.text
    token: str = response.json()["access_token"]
    return token


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def token_for(user_id: uuid.UUID) -> str:
    """A token signed with the key of the application, current by the real clock."""
    return TokenManager(token_config()).create(user_id).token


# === logging in =====================================================================


def test_the_right_credentials_give_a_signed_token_with_an_expiry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    user_id = seed(settings, "ayse")

    with TestClient(create_app(settings)) as client:
        response = client.post(LOGIN, data={"username": "ayse", "password": PASSWORD})

    body = response.json()
    assert response.status_code == 200
    assert set(body) == {"access_token", "token_type", "expires_in"}
    assert body["token_type"] == "bearer" and body["expires_in"] == 30 * 60
    claims = TokenManager(token_config()).decode(body["access_token"])
    assert claims.subject == user_id
    assert claims.expires_at - claims.issued_at == (claims.expires_at - claims.issued_at).__class__(
        minutes=30
    )


def test_the_token_response_must_not_be_cached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")

    with TestClient(create_app(settings)) as client:
        response = client.post(LOGIN, data={"username": "ayse", "password": PASSWORD})

    assert (
        response.headers["cache-control"] == "no-store" and response.headers["pragma"] == "no-cache"
    )


def test_the_lifetime_comes_from_the_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch).model_copy(
        update={"auth_access_token_expire_minutes": 5}
    )
    seed(settings, "ayse")

    with TestClient(create_app(settings)) as client:
        assert (
            client.post(LOGIN, data={"username": "ayse", "password": PASSWORD}).json()["expires_in"]
            == 300
        )


@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("nobody", PASSWORD),  # no such user
        ("ayse", "the wrong password"),
        ("AYSE", "the wrong password"),
        ("a@b.com", PASSWORD),  # not even a possible user name
        ("off", PASSWORD),  # switched off
    ],
)
def test_a_wrong_login_is_a_401_with_one_answer_for_every_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, username: str, password: str
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")
    seed(settings, "off", active=False)

    with TestClient(create_app(settings)) as client:
        response = client.post(LOGIN, data={"username": username, "password": password})

    body = response.json()
    assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
    assert (body["error"], body["code"]) == (
        "Incorrect username or password",
        "invalid_credentials",
    )
    assert set(body) == {"error", "code", "request_id"}  # the standard error, nothing about why


@pytest.mark.parametrize(
    "form", [{"username": "ayse", "password": ""}, {"username": "", "password": "x"}]
)
def test_an_empty_field_is_a_malformed_request_not_a_wrong_login(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, form: dict[str, str]
) -> None:
    """A form field that is empty counts as missing: 422, and no word of what was typed."""
    settings = auth_settings(tmp_path, monkeypatch)

    with TestClient(create_app(settings)) as client:
        response = client.post(LOGIN, data=form)

    assert response.status_code == 422 and response.json()["code"] == "request_validation_error"


def test_a_login_that_is_not_a_form_is_refused_without_repeating_the_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)

    with TestClient(create_app(settings)) as client:
        as_json = client.post(LOGIN, json={"username": "ayse", "password": "Marker-Json-6673"})
        no_user = client.post(LOGIN, data={"password": "Marker-Form-2291"})

    for response in (as_json, no_user):
        assert response.status_code == 422 and response.json()["code"] == "request_validation_error"
        assert "Marker" not in response.text


def test_login_does_not_accept_the_credentials_in_the_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")

    with TestClient(create_app(settings)) as client:
        response = client.post(f"{LOGIN}?username=ayse&password={PASSWORD}")

    assert response.status_code == 422  # a password in an address would end up in every access log


def test_get_is_not_a_way_to_log_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = auth_settings(tmp_path, monkeypatch)

    with TestClient(create_app(settings)) as client:
        assert client.get(LOGIN).status_code == 405


# === the protected endpoint: 401 for every way of not being authenticated ===========


def test_a_request_without_a_token_is_a_401_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(create_app(auth_settings(tmp_path, monkeypatch))) as client:
        response = client.get(ME)

    body = response.json()
    assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
    assert (body["error"], body["code"]) == ("Not authenticated", "not_authenticated")
    assert body["request_id"] and response.headers["x-request-id"] == body["request_id"]


@pytest.mark.parametrize(
    "header",
    [
        "", "Bearer", "Bearer ", "Bearer  ", "Basic dXNlcjpwYXNz", "Token abc", "Bearer a b",
        "Bearer not.a.token", "Bearer null", "Bearer undefined", "bearer", "BearerX abc", "abc",
        "Digest username=x",
    ],
)  # fmt: skip
def test_a_header_that_carries_no_valid_token_is_a_401(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, header: str
) -> None:
    with TestClient(create_app(auth_settings(tmp_path, monkeypatch))) as client:
        response = client.get(ME, headers={"Authorization": header})

    assert response.status_code == 401 and response.json()["code"] == "not_authenticated"
    assert response.headers["www-authenticate"] == "Bearer"


def test_a_token_anywhere_but_the_header_does_not_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")

    with TestClient(create_app(settings)) as client:
        token = log_in(client)
        in_query = client.get(f"{ME}?access_token={token}&token={token}")
        client.cookies.set("access_token", token)
        client.cookies.set("token", token)
        in_cookie = client.get(ME)
        client.cookies.clear()
        in_other_header = client.get(ME, headers={"X-Access-Token": token, "X-Auth-Token": token})

    for response in (in_query, in_cookie, in_other_header):
        assert response.status_code == 401


def test_a_valid_token_in_any_case_of_the_scheme_is_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")

    with TestClient(create_app(settings)) as client:
        token = log_in(client)
        statuses = [
            client.get(ME, headers={"Authorization": f"{scheme} {token}"}).status_code
            for scheme in ("Bearer", "bearer", "BEARER")
        ]

    assert statuses == [200, 200, 200]  # the scheme of the header is case-insensitive (RFC 7235)


def test_a_valid_token_identifies_the_user(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    user_id = seed(settings, "ayse")

    with TestClient(create_app(settings)) as client:
        response = client.get(ME, headers=bearer(log_in(client)))

    assert response.status_code == 200
    body = response.json()
    assert {k: body[k] for k in ("id", "username", "plan", "monthly_token_quota")} == {
        "id": str(user_id), "username": "ayse", "plan": "free", "monthly_token_quota": 100_000,
    }  # fmt: skip
    assert set(body) == {
        "id",
        "username",
        "plan",
        "monthly_token_quota",
        "role",
        "consent_policy_version",
        "consent_timestamp",
        "consent_required",
    }
    assert body["consent_policy_version"] == POLICY and body["consent_required"] is False
    assert "password" not in response.text and "$2b$" not in response.text


def test_two_users_are_told_apart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    first, second = seed(settings, "ayse"), seed(settings, "mehmet")

    with TestClient(create_app(settings)) as client:
        a = client.get(ME, headers=bearer(log_in(client, "ayse"))).json()["id"]
        b = client.get(ME, headers=bearer(log_in(client, "mehmet"))).json()["id"]

    assert (a, b) == (str(first), str(second))


# --- tokens that are not good -------------------------------------------------------


def forged_tokens(user_id: uuid.UUID) -> dict[str, str]:
    """Tokens that are wrong in one way each (all the others are good, and not yet expired)."""
    import base64
    import json

    import jwt

    now = int(utc_now().timestamp())
    good: dict[str, object] = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + 1800,
        "iss": "cookiez-api",
        "aud": "cookiez-clients",
        "jti": "x",
        "typ": "access",
    }

    def signed(key: str = KEY, algorithm: str = "HS256", **changes: object) -> str:
        return jwt.encode(good | changes, key, algorithm=algorithm)

    def part(value: dict[str, object]) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()

    without_subject = {k: v for k, v in good.items() if k != "sub"}
    return {
        "expired an hour ago": signed(exp=now - 3600, iat=now - 5400),
        "signed with another key": signed(key=KEY[::-1]),
        "alg none": f"{part({'alg': 'none', 'typ': 'JWT'})}.{part(good)}.",
        "another audience": signed(aud="other"),
        "another issuer": signed(iss="other"),
        "a refresh token": signed(typ="refresh"),
        "no subject": jwt.encode(without_subject, KEY, algorithm="HS256"),
        "a subject that is no id": signed(sub="admin"),
        "another algorithm": signed(algorithm="HS512"),
        "from the future": signed(iat=now + 3600, exp=now + 7200),
    }


def test_a_token_that_is_not_genuine_or_not_current_is_a_401_with_one_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    user_id = seed(settings, "ayse")

    with TestClient(create_app(settings)) as client:
        answers = {
            label: client.get(ME, headers=bearer(token))
            for label, token in forged_tokens(user_id).items()
        }
        valid = client.get(ME, headers=bearer(log_in(client)))

    assert valid.status_code == 200
    assert {r.status_code for r in answers.values()} == {401}, {
        label: r.status_code for label, r in answers.items()
    }
    assert {(r.json()["error"], r.json()["code"]) for r in answers.values()} == {
        ("Not authenticated", "not_authenticated")
    }


def test_a_tampered_token_is_a_401(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")

    with TestClient(create_app(settings)) as client:
        token = log_in(client)
        header, payload, signature = token.split(".")
        flipped = signature[:-2] + ("A" if signature[-2] != "A" else "B") + signature[-1]
        statuses = {
            "signature": client.get(
                ME, headers=bearer(f"{header}.{payload}.{flipped}")
            ).status_code,
            "no signature": client.get(ME, headers=bearer(f"{header}.{payload}.")).status_code,
            "truncated": client.get(ME, headers=bearer(token[:-10])).status_code,
            "extended": client.get(ME, headers=bearer(token + "AAAA")).status_code,
            "too long": client.get(ME, headers=bearer("a" * 5000)).status_code,
        }

    assert set(statuses.values()) == {401}, statuses


def test_a_token_whose_account_is_gone_or_switched_off_is_a_401(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")
    ghost = token_for(uuid.uuid4())  # a good token, for an account that does not exist

    with TestClient(create_app(settings)) as client:
        token = log_in(client)
        assert client.get(ME, headers=bearer(token)).status_code == 200
        gone = client.get(ME, headers=bearer(ghost))
        asyncio.run(_switch_off(settings, "ayse"))
        off = client.get(ME, headers=bearer(token))

    assert gone.status_code == 401 and off.status_code == 401
    assert gone.json() == off.json() | {"request_id": gone.json()["request_id"]}


async def _switch_off(settings: Settings, username: str) -> None:
    from app.db.repositories import UserRepository
    from app.schemas.accounts import UserUpdate

    database = Database(settings)
    try:
        async with database.session() as session:
            users = UserRepository(session)
            user = await users.get_by_username(username)
            assert user is not None
            await users.update(user.id, UserUpdate(is_active=False))
    finally:
        await database.dispose()


# === the user is put in the request pipeline ========================================


def probe_app(settings: Settings) -> FastAPI:
    app = create_app(settings)

    def seen(request: Request) -> str:
        user = request.state.user
        assert isinstance(user, CurrentUser)
        return str(user.id)

    @app.get("/probe/context")
    async def context(
        user: Annotated[CurrentUser, Depends(get_current_user)],
        later: Annotated[str, Depends(seen)],
    ) -> dict[str, str]:
        # ``later`` runs after the user was resolved: it reads the request, not a header
        return {"argument": str(user.id), "request_state": later}

    @app.get("/probe/open")
    async def open_route() -> dict[str, str]:
        return {"open": "yes"}

    guarded = APIRouter(prefix="/probe/guarded", dependencies=[Depends(get_current_user)])

    @guarded.get("/a")
    async def a() -> str:
        return "a"

    @guarded.post("/b")
    async def b() -> str:
        return "b"

    @guarded.delete("/c")
    async def c() -> str:
        return "c"

    app.include_router(guarded)
    return app


def test_the_user_is_given_to_the_route_and_set_on_the_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    user_id = seed(settings, "ayse")

    with TestClient(probe_app(settings)) as client:
        response = client.get("/probe/context", headers=bearer(log_in(client)))

    assert response.status_code == 200
    assert response.json() == {"argument": str(user_id), "request_state": str(user_id)}


def test_a_router_with_the_dependency_is_closed_to_the_unauthenticated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")

    with TestClient(probe_app(settings)) as client:
        blocked = [
            client.get("/probe/guarded/a"),
            client.post("/probe/guarded/b"),
            client.delete("/probe/guarded/c"),
            client.get("/probe/guarded/a", headers={"Authorization": "Bearer nonsense"}),
            client.get("/probe/context"),
        ]
        token = log_in(client)
        allowed = [
            client.get("/probe/guarded/a", headers=bearer(token)),
            client.post("/probe/guarded/b", headers=bearer(token)),
            client.delete("/probe/guarded/c", headers=bearer(token)),
        ]
        open_one = client.get("/probe/open")

    assert [r.status_code for r in blocked] == [401] * 5
    assert [r.status_code for r in allowed] == [200] * 3 and open_one.status_code == 200


def test_the_request_state_has_no_user_on_a_route_that_does_not_ask(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    app = create_app(settings)

    @app.get("/probe/who")
    async def who(request: Request) -> dict[str, bool]:
        return {"has_user": hasattr(request.state, "user")}

    with TestClient(app) as client:
        assert client.get("/probe/who").json() == {"has_user": False}


# --- a missing token is a 401 before the database is asked --------------------------


def test_without_a_token_the_answer_is_401_even_when_the_database_is_down() -> None:
    app = create_app(settings_for(UNREACHABLE))  # no start-up: there is no database at all

    response = TestClient(app).get(ME)

    assert response.status_code == 401 and response.json()["code"] == "not_authenticated"


def test_with_a_good_token_but_without_a_database_the_answer_is_503() -> None:
    settings = settings_for(UNREACHABLE).model_copy(update={"auth_secret_key": SecretStr(KEY)})
    app = create_app(settings)  # no start-up: there is no database at all

    response = TestClient(app).get(ME, headers=bearer(token_for(uuid.uuid4())))

    assert response.status_code == 503 and response.json()["code"] == "database_unavailable"


# === opening an account: closed unless the installation opens it ====================


def test_registration_is_closed_by_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    assert settings.auth_registration_enabled is False

    with TestClient(create_app(settings)) as client:
        response = client.post("/api/v1/auth/register", json=sign_up("ayse", PASSWORD))
        login = client.post(LOGIN, data={"username": "ayse", "password": PASSWORD})

    assert response.status_code == 403 and response.json()["code"] == "registration_disabled"
    assert login.status_code == 401  # nothing was created


def test_an_account_can_be_opened_and_used_when_registration_is_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch, registration=True)

    with TestClient(create_app(settings)) as client:
        created = client.post("/api/v1/auth/register", json=sign_up("Ayse", "Marker-Reg-5512-xyz"))
        token = log_in(client, "ayse", "Marker-Reg-5512-xyz")
        me = client.get(ME, headers=bearer(token))

    assert created.status_code == 201
    assert set(created.json()) == {
        "id",
        "username",
        "plan",
        "monthly_token_quota",
        "is_active",
        "role",
        "consent_policy_version",
        "consent_timestamp",
        "created_at",
        "updated_at",
    }
    assert created.json()["username"] == "ayse"
    assert (
        created.json()["consent_policy_version"] == POLICY and created.json()["consent_timestamp"]
    )
    assert (
        "Marker" not in created.text
        and "$2b$" not in created.text
        and "password" not in created.text
    )
    assert me.json()["id"] == created.json()["id"]


def test_a_user_name_that_is_taken_is_a_409(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch, registration=True)
    seed(settings, "ayse")

    with TestClient(create_app(settings)) as client:
        response = client.post("/api/v1/auth/register", json=sign_up("AYSE", PASSWORD))

    assert response.status_code == 409 and response.json()["code"] == "username_taken"


@pytest.mark.parametrize(
    "body",
    [
        {"username": "ayse@example.com", "password": PASSWORD},  # an e-mail is not a user name
        {"username": "ab", "password": PASSWORD},
        {"username": "ayse", "password": "Marker-shrt"},
        {"username": "ayse", "password": "x" * 80},
        {"username": "ayse", "password": "ayse-in-the-password"},
        {"username": "ayse", "password": PASSWORD, "email": "someone@example.com"},
        {"username": "ayse"},
        {"password": PASSWORD},
        {},
    ],
)
def test_a_registration_that_breaks_a_rule_is_a_422_that_repeats_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: dict[str, str]
) -> None:
    settings = auth_settings(tmp_path, monkeypatch, registration=True)

    with TestClient(create_app(settings)) as client:
        response = client.post("/api/v1/auth/register", json=body)

    assert response.status_code == 422 and response.json()["code"] == "request_validation_error"
    for value in body.values():
        assert value not in response.text or value in {
            "ayse",
            "ab",
        }  # (field names may be said, values not)
    assert "Marker" not in response.text and "someone@example.com" not in response.text


def test_the_reasons_a_password_is_refused_are_told_without_the_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch, registration=True)

    with TestClient(create_app(settings)) as client:
        response = client.post("/api/v1/auth/register", json=sign_up("ayse", "Marker-1"))

    details = response.json()["details"]
    assert any("at least 12" in d["reason"] for d in details)
    assert "Marker" not in response.text


# === changing the password ==========================================================


PASSWORD_URL = "/api/v1/auth/password"
NEW = "a completely different password"


def test_a_password_change_cancels_the_old_tokens_and_the_old_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")

    with TestClient(create_app(settings)) as client:
        old = log_in(client)
        assert client.get(ME, headers=bearer(old)).status_code == 200
        import time

        time.sleep(1.1)  # the times in a token are whole seconds
        changed = client.post(
            PASSWORD_URL,
            json={"current_password": PASSWORD, "new_password": NEW},
            headers=bearer(old),
        )
        fresh = changed.json()["access_token"]
        statuses = {
            "old token": client.get(ME, headers=bearer(old)).status_code,
            "new token": client.get(ME, headers=bearer(fresh)).status_code,
            "old password": client.post(
                LOGIN, data={"username": "ayse", "password": PASSWORD}
            ).status_code,
            "new password": client.post(
                LOGIN, data={"username": "ayse", "password": NEW}
            ).status_code,
        }

    assert changed.status_code == 200 and changed.headers["cache-control"] == "no-store"
    assert statuses == {
        "old token": 401,
        "new token": 200,
        "old password": 401,
        "new password": 200,
    }


def test_a_password_change_needs_the_right_current_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")

    with TestClient(create_app(settings)) as client:
        token = log_in(client)
        refused = client.post(
            PASSWORD_URL,
            json={"current_password": "not it", "new_password": NEW},
            headers=bearer(token),
        )
        still_works = client.get(ME, headers=bearer(token))
        login = client.post(LOGIN, data={"username": "ayse", "password": PASSWORD})

    assert refused.status_code == 403 and refused.json()["code"] == "current_password_incorrect"
    assert "www-authenticate" not in refused.headers  # the token is fine: this is not a 401
    assert still_works.status_code == 200 and login.status_code == 200


def test_a_password_change_needs_a_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")

    with TestClient(create_app(settings)) as client:
        response = client.post(
            PASSWORD_URL, json={"current_password": PASSWORD, "new_password": NEW}
        )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        {"current_password": PASSWORD, "new_password": PASSWORD},
        {"current_password": PASSWORD, "new_password": "short"},
        {"current_password": PASSWORD, "new_password": "x" * 100},
        {"current_password": PASSWORD},
        {"new_password": NEW},
    ],
)
def test_a_password_change_that_breaks_a_rule_is_a_422_that_repeats_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: dict[str, str]
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")

    with TestClient(create_app(settings)) as client:
        response = client.post(PASSWORD_URL, json=body, headers=bearer(log_in(client)))

    assert response.status_code == 422
    assert PASSWORD not in response.text and "x" * 20 not in response.text


# === the first protected route that is about the product: my usage ==================


def test_the_usage_of_the_signed_in_account_needs_a_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(create_app(auth_settings(tmp_path, monkeypatch))) as client:
        response = client.get("/api/v1/usage/me")

    assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"


def test_each_account_sees_its_own_usage_and_nobody_elses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.db.repositories import UsageLogRepository, UserRepository
    from app.schemas.accounts import UsageLogCreate
    from app.services.usage import UsageService

    settings = auth_settings(tmp_path, monkeypatch)
    ayse, mehmet = seed(settings, "ayse"), seed(settings, "mehmet")

    async def spend(user_id: uuid.UUID, tokens: int) -> None:
        database = Database(settings)
        try:
            async with database.session() as session:
                service = UsageService(UsageLogRepository(session), UserRepository(session))
                await service.record(
                    UsageLogCreate(user_id=user_id, operation="optimization", input_tokens=tokens)
                )
        finally:
            await database.dispose()

    asyncio.run(spend(ayse, 1234))
    asyncio.run(spend(mehmet, 99))

    with TestClient(create_app(settings)) as client:
        mine = client.get("/api/v1/usage/me", headers=bearer(log_in(client, "ayse"))).json()
        theirs = client.get("/api/v1/usage/me", headers=bearer(log_in(client, "mehmet"))).json()

    assert (mine["user_id"], mine["tokens_used"], mine["tokens_remaining"]) == (
        str(ayse),
        1234,
        98_766,
    )
    assert (theirs["user_id"], theirs["tokens_used"]) == (str(mehmet), 99)
    assert mine["over_quota"] is False


# === what the documentation says ====================================================


def test_the_openapi_description_shows_a_password_flow_and_which_routes_are_locked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    schema = create_app(auth_settings(tmp_path, monkeypatch)).openapi()

    flows = next(iter(schema["components"]["securitySchemes"].values()))["flows"]
    assert flows["password"]["tokenUrl"] == LOGIN
    locked = {
        path
        for path, ops in schema["paths"].items()
        if any("security" in op for op in ops.values())
    }
    assert locked == {
        ME,
        PASSWORD_URL,
        "/api/v1/usage/me",
        "/api/v1/users/me",
        "/api/v1/consent/me",
        "/api/v1/consent/me/marketing",
        "/api/v1/cv/parse",
        "/api/v1/cv/render",
        "/api/v1/match/analyze",
        "/api/v1/match/analyze-mine",
        "/api/v1/match/optimize",
        "/api/v1/match/optimize-saved",
        "/api/v1/users/me/onboarding",
        "/api/v1/jobs/search",
        "/api/v1/users/me/export",
        "/api/v1/users/me/career",
        "/api/v1/auth/refresh",
        "/api/v1/users/me/saved-cv",
        "/api/v1/users/me/alert",
        "/api/v1/vault/cv",
        "/api/v1/vault/cv/status",
        "/api/v1/vault/alert",
        "/api/v1/vault/alert/run",
        "/api/v1/vault/alert/seen",
        "/api/v1/vault/jobs",
        "/api/v1/vault/jobs/{job_id}",
        "/api/v1/users/me/saved-jobs",
        "/api/v1/interview/pool",
        "/api/v1/interview/pool/{category}",
        "/api/v1/interview/more",
        "/api/v1/interview/feedback",
    }
    for open_path in (LOGIN, "/api/v1/auth/register", "/health", "/health/ready"):
        assert not any("security" in op for op in schema["paths"][open_path].values()), open_path


def test_the_login_form_is_documented_as_a_form(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    schema = create_app(auth_settings(tmp_path, monkeypatch)).openapi()

    content = schema["paths"][LOGIN]["post"]["requestBody"]["content"]

    assert list(content) == ["application/x-www-form-urlencoded"]


# === a browser calling from another origin ==========================================


def test_a_browser_may_send_the_authorization_header_from_an_allowed_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(create_app(auth_settings(tmp_path, monkeypatch))) as client:
        allowed = client.options(
            ME,
            headers={
                "Origin": "http://localhost:8501",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            },
        )
        refused = client.options(
            ME,
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            },
        )

    assert (
        allowed.status_code == 200
        and "authorization" in allowed.headers["access-control-allow-headers"].lower()
    )
    assert "access-control-allow-origin" not in refused.headers


# === what is logged =================================================================


def test_no_password_no_token_and_no_header_reaches_a_log_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    password = "Marker-Http-Pass-7741-q"
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "markeruser", password)

    with caplog.at_level(logging.DEBUG), TestClient(create_app(settings)) as client:
        client.post(LOGIN, data={"username": "markeruser", "password": "Marker-Wrong-0000-z"})
        client.post(LOGIN, data={"username": "markernobody", "password": password})
        client.post(LOGIN, data={"password": "Marker-Form-1111"})
        token = log_in(client, "markeruser", password)
        client.get(ME, headers=bearer(token))
        client.get(ME, headers=bearer(token + "x"))
        client.get(ME, headers={"Authorization": "Bearer Marker-Raw-Header-2222"})
        client.get(ME)

    for secret in (
        password,
        "Marker-Wrong",
        "Marker-Form",
        "Marker-Raw-Header",
        token,
        "markeruser",
        "markernobody",
    ):
        assert secret not in caplog.text, secret
    assert "Authorization" not in caplog.text and "Bearer " not in caplog.text
    assert "auth_login_failed reason=bad_password" in caplog.text
    assert "auth_token_rejected reason=no_token" in caplog.text
