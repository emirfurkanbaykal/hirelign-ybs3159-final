"""The authentication service: accounts, login, password change, and recognizing a token."""

import logging
import uuid
from unittest.mock import AsyncMock

import pytest
from pydantic import SecretStr

from app.core.exceptions import (
    CurrentPasswordIncorrectError,
    DatabaseOperationError,
    InvalidCredentialsError,
    NotAuthenticatedError,
    RegistrationDisabledError,
    UsernameTakenError,
)
from app.core.security import PasswordHasher, TokenManager
from app.db.models import User
from app.db.repositories import UserRepository
from app.schemas.accounts import UserCreate, UserUpdate
from app.schemas.auth import PasswordChangeRequest
from tests.auth_helpers import (
    HASH_SHAPE,
    KEY,
    PASSWORD,
    Clock,
    CountingHasher,
    api_key_only_account,
    build_service,
    registration,
    signup,
    token_config,
)
from tests.db_helpers import fresh_database

pytestmark = pytest.mark.anyio

NEW_PASSWORD = "a completely different password"


def change(current: str = PASSWORD, new: str = NEW_PASSWORD) -> PasswordChangeRequest:
    return PasswordChangeRequest(current_password=SecretStr(current), new_password=SecretStr(new))


def everything_given_to(*mocks: AsyncMock) -> str:
    """All the arguments of all the calls, as text: what a repository was handed."""
    return " | ".join(repr(call) for mock in mocks for call in mock.call_args_list)


# === opening an account: the password is hashed before the repository sees anything ===


async def test_a_new_account_is_stored_with_a_hash_and_never_with_the_password() -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)
        users.create = AsyncMock(wraps=users.create)  # type: ignore[method-assign]
        users.update = AsyncMock(wraps=users.update)  # type: ignore[method-assign]

        account = await service.register(signup(password="Marker-Password-5531-x"))

        given = everything_given_to(users.create, users.update)
        assert "Marker-Password-5531-x" not in given and "Marker" not in given
        stored = await users.get(account.id)
        assert stored is not None and stored.password_hash is not None
        assert HASH_SHAPE.fullmatch(stored.password_hash)
        assert "Marker" not in " ".join(
            str(getattr(stored, column.name)) for column in type(stored).__table__.columns
        )


async def test_the_hash_that_is_stored_is_the_hash_of_that_password() -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)

        account = await service.register(signup())

        stored = await users.get(account.id)
        assert stored is not None and stored.password_hash is not None
        assert PasswordHasher(4).verify(PASSWORD, stored.password_hash) is True
        assert PasswordHasher(4).verify(PASSWORD + "x", stored.password_hash) is False


async def test_the_repository_is_given_a_hash_only_after_the_hasher_has_made_one() -> None:
    order: list[str] = []

    class OrderedHasher(CountingHasher):
        def hash(self, password: str) -> str:
            order.append("hash")
            return super().hash(password)

    class OrderedUsers(UserRepository):
        async def create(self, data: UserCreate) -> User:
            order.append("create")
            return await super().create(data)

    async with fresh_database() as database, database.session() as session:
        service, _ = build_service(session, hasher=OrderedHasher(), users=OrderedUsers(session))

        await service.register(signup())

    assert order == ["hash", "create"]


async def test_a_new_account_has_a_handle_a_time_of_password_change_and_no_hash_in_the_answer() -> (
    None
):
    async with fresh_database() as database, database.session() as session:
        clock = Clock()
        service, users = build_service(session, clock)

        account = await service.register(signup("Ayse"))

        assert account.username == "ayse" and account.plan == "free"
        assert (
            "password_hash" not in account.model_dump() and "$2b$" not in account.model_dump_json()
        )
        stored = await users.get(account.id)
        assert stored is not None and stored.password_changed_at is not None
        assert stored.password_changed_at.replace(tzinfo=clock.now.tzinfo) == clock.now


async def test_the_account_is_committed_before_the_answer() -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)
        users.commit = AsyncMock(wraps=users.commit)  # type: ignore[method-assign]

        await service.register(signup())

        users.commit.assert_awaited_once()


async def test_an_operator_can_open_an_account_with_a_plan_and_a_quota() -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session, registration_enabled=False)

        account = await service.create_account(
            registration("operator"), plan="pro", monthly_token_quota=5_000_000
        )

        stored = await users.get(account.id)
        assert stored is not None and (stored.plan, stored.monthly_token_quota) == (
            "pro",
            5_000_000,
        )


async def test_registration_that_is_closed_does_nothing_at_all() -> None:
    async with fresh_database() as database, database.session() as session:
        hasher = CountingHasher()
        service, users = build_service(session, hasher=hasher, registration_enabled=False)

        with pytest.raises(RegistrationDisabledError) as error:
            await service.register(signup())

        assert (error.value.code, error.value.http_status) == ("registration_disabled", 403)
        assert hasher.hashed == 0 and await users.count() == 0  # not even the work of a hash


async def test_a_user_name_that_is_taken_is_refused_whatever_its_case() -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)
        await service.register(signup("ayse"))

        for attempt in ("ayse", "AYSE", " Ayse "):
            with pytest.raises(UsernameTakenError) as error:
                await service.register(signup(attempt))
            assert (error.value.code, error.value.http_status) == ("username_taken", 409)

        assert await users.count() == 1


async def test_after_a_refused_user_name_the_session_still_works() -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)
        await service.register(signup("ayse"))
        with pytest.raises(UsernameTakenError):
            await service.register(signup("ayse"))

        other = await service.register(signup("mehmet"))

        assert (await users.get(other.id)) is not None


# === logging in =====================================================================


async def test_the_right_user_name_and_password_give_a_token_for_that_account() -> None:
    async with fresh_database() as database, database.session() as session:
        clock = Clock()
        service, users = build_service(session, clock)
        account = await service.register(signup())

        answer = await service.login("ayse", PASSWORD)

        assert answer.token_type == "bearer" and answer.expires_in == 30 * 60
        claims = TokenManager(token_config(), clock=clock).decode(answer.access_token)
        assert claims.subject == account.id and claims.issued_at == clock.now


@pytest.mark.parametrize("typed", ["ayse", "AYSE", "  Ayse  ", "aYsE"])
async def test_the_user_name_is_not_case_sensitive_and_spaces_around_it_do_not_count(
    typed: str,
) -> None:
    async with fresh_database() as database, database.session() as session:
        service, _ = build_service(session)
        await service.register(signup())

        assert (await service.login(typed, PASSWORD)).access_token


async def test_the_password_is_case_sensitive_and_spaces_in_it_count() -> None:
    async with fresh_database() as database, database.session() as session:
        service, _ = build_service(session)
        await service.register(signup())

        for wrong in (PASSWORD.upper(), PASSWORD + " ", " " + PASSWORD):
            with pytest.raises(InvalidCredentialsError):
                await service.login("ayse", wrong)


async def failed_logins(service: object, users: object) -> dict[str, InvalidCredentialsError]:
    """Every way a login can be wrong, and what each one answered."""
    from app.services.auth import AuthService

    assert isinstance(service, AuthService)
    answers: dict[str, InvalidCredentialsError] = {}
    attempts = {
        "unknown user": ("nobody", PASSWORD),
        "wrong password": ("ayse", "not the password at all"),
        "switched off": ("off", PASSWORD),
        "no password set": ("apikeyonly", PASSWORD),
        "not a user name": ("a@b.com", PASSWORD),
        "empty user name": ("", PASSWORD),
        "empty password": ("ayse", ""),
        "too long a password": ("ayse", "x" * 5000),
    }
    for label, (username, password) in attempts.items():
        with pytest.raises(InvalidCredentialsError) as error:
            await service.login(username, password)
        answers[label] = error.value
    return answers


async def test_whatever_is_wrong_the_answer_is_the_same() -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)
        await service.register(signup("ayse"))
        off = await service.register(signup("off"))
        await users.update(off.id, UserUpdate(is_active=False))
        await users.commit()

        answers = await failed_logins(service, users)

        assert {(e.message, e.code, e.http_status) for e in answers.values()} == {
            ("Incorrect username or password", "invalid_credentials", 401)
        }
        assert {tuple(e.headers.items()) for e in answers.values()} == {
            (("WWW-Authenticate", "Bearer"),)
        }


async def test_a_switched_off_account_cannot_log_in_even_with_the_right_password() -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)
        account = await service.register(signup())
        await users.update(account.id, UserUpdate(is_active=False))

        with pytest.raises(InvalidCredentialsError):
            await service.login("ayse", PASSWORD)


async def test_an_account_that_only_uses_api_keys_cannot_log_in() -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)
        await api_key_only_account(users)

        for username in ("", "x" * 40, "anything"):
            with pytest.raises(InvalidCredentialsError):
                await service.login(username, PASSWORD)


# --- the same work for every answer, so that the time tells nothing -----------------


async def test_a_user_that_does_not_exist_costs_the_same_work_as_one_that_does() -> None:
    async with fresh_database() as database, database.session() as session:
        hasher = CountingHasher()
        service, _ = build_service(session, hasher=hasher)
        await service.register(signup())
        hashed_before = hasher.hashed

        with pytest.raises(InvalidCredentialsError):
            await service.login("ayse", "wrong password")  # a real user, a wrong password
        real = (hasher.checked, hasher.unknown)
        with pytest.raises(InvalidCredentialsError):
            await service.login("nobody", "wrong password")  # no such user

        assert real == (1, 0)  # one real check
        assert (hasher.checked, hasher.unknown) == (
            2,
            1,
        )  # and one check against the dummy: a full bcrypt run
        assert hasher.hashed - hashed_before == 1  # (the dummy hash is made once)


@pytest.mark.parametrize("username", ["nobody", "a@b.com", "x", "", "ünlü", "a" * 50])
async def test_every_kind_of_unknown_user_does_the_work_of_a_check(username: str) -> None:
    async with fresh_database() as database, database.session() as session:
        hasher = CountingHasher()
        service, _ = build_service(session, hasher=hasher)

        with pytest.raises(InvalidCredentialsError):
            await service.login(username, PASSWORD)

        assert hasher.unknown == 1 and hasher.checked >= 1


async def test_a_switched_off_account_and_one_without_a_password_also_do_the_work_of_a_check() -> (
    None
):
    async with fresh_database() as database, database.session() as session:
        hasher = CountingHasher()
        service, users = build_service(session, hasher=hasher)
        off = await service.register(signup("off"))
        await users.update(off.id, UserUpdate(is_active=False))
        await api_key_only_account(users)

        with pytest.raises(InvalidCredentialsError):
            await service.login("off", PASSWORD)
        assert hasher.unknown == 1
        with pytest.raises(InvalidCredentialsError):
            await service.login("anything", PASSWORD)
        assert hasher.unknown == 2


async def test_a_name_that_cannot_be_a_user_name_is_not_even_looked_up() -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)
        users.get_by_username = AsyncMock(wraps=users.get_by_username)  # type: ignore[method-assign]

        for username in ("a@b.com", "x", "with space", ""):
            with pytest.raises(InvalidCredentialsError):
                await service.login(username, PASSWORD)

        users.get_by_username.assert_not_awaited()


# --- a hash that is weaker than today's setting is replaced at the next right login ---


async def test_an_old_weaker_hash_is_replaced_by_a_stronger_one_at_the_next_login() -> None:
    async with fresh_database() as database, database.session() as session:
        weak, users = build_service(session, hasher=PasswordHasher(4))
        account = await weak.register(signup())
        before = await users.get(account.id)
        assert before is not None and before.password_hash is not None
        old_hash, old_change = before.password_hash, before.password_changed_at
        strong, _ = build_service(session, hasher=PasswordHasher(6))

        await strong.login("ayse", PASSWORD)

        after = await users.get(account.id)
        assert after is not None and after.password_hash is not None
        assert after.password_hash.startswith("$2b$06$") and after.password_hash != old_hash
        assert PasswordHasher(6).verify(PASSWORD, after.password_hash)
        assert after.password_changed_at == old_change  # a rehash is not a password change


async def test_a_login_with_a_current_hash_does_not_write_anything() -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)
        await service.register(signup())
        users.update = AsyncMock(wraps=users.update)  # type: ignore[method-assign]

        await service.login("ayse", PASSWORD)

        users.update.assert_not_awaited()


async def test_a_failure_to_upgrade_the_hash_does_not_fail_the_login(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with fresh_database() as database, database.session() as session:
        weak, users = build_service(session, hasher=PasswordHasher(4))
        await weak.register(signup())
        strong, strong_users = build_service(session, hasher=PasswordHasher(6))
        strong_users.update = AsyncMock(  # type: ignore[method-assign]
            side_effect=DatabaseOperationError("down")
        )

        with caplog.at_level(logging.WARNING):
            answer = await strong.login("ayse", PASSWORD)

        assert (
            answer.access_token
            and "auth_rehash_failed error_type=DatabaseOperationError" in caplog.text
        )


# === changing a password ============================================================


async def test_a_password_can_be_changed_and_only_the_new_one_works_afterwards() -> None:
    async with fresh_database() as database, database.session() as session:
        service, _ = build_service(session)
        account = await service.register(signup())

        answer = await service.change_password(account.id, change())

        assert answer.access_token
        assert (await service.login("ayse", NEW_PASSWORD)).access_token
        with pytest.raises(InvalidCredentialsError):
            await service.login("ayse", PASSWORD)


async def test_a_changed_password_is_hashed_before_the_repository_sees_it() -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)
        account = await service.register(signup())
        users.update = AsyncMock(wraps=users.update)  # type: ignore[method-assign]

        await service.change_password(account.id, change(new="Marker-New-9921-passw"))

        given = everything_given_to(users.update)
        assert "Marker" not in given and PASSWORD not in given and "$2b$04$" in given
        stored = await users.get(account.id)
        assert stored is not None and stored.password_hash is not None
        assert HASH_SHAPE.fullmatch(stored.password_hash)


async def test_a_wrong_current_password_changes_nothing() -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)
        account = await service.register(signup())
        before = await users.get(account.id)
        assert before is not None
        old_hash = before.password_hash

        with pytest.raises(CurrentPasswordIncorrectError) as error:
            await service.change_password(account.id, change(current="not the password"))

        assert (error.value.code, error.value.http_status) == ("current_password_incorrect", 403)
        after = await users.get(account.id)
        assert after is not None and after.password_hash == old_hash
        assert (await service.login("ayse", PASSWORD)).access_token


@pytest.mark.parametrize("state", ["missing", "switched off", "api keys only"])
async def test_an_account_that_cannot_sign_in_cannot_change_a_password(state: str) -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)
        account = await service.register(signup())
        target = {"missing": uuid.uuid4(), "switched off": account.id, "api keys only": None}[state]
        if state == "switched off":
            await users.update(account.id, UserUpdate(is_active=False))
        if target is None:
            target = await api_key_only_account(users)

        with pytest.raises(NotAuthenticatedError):
            await service.change_password(target, change())


async def test_a_changed_password_cancels_the_tokens_made_before_and_not_the_new_one() -> None:
    async with fresh_database() as database, database.session() as session:
        clock = Clock()
        service, _ = build_service(session, clock)
        account = await service.register(signup())
        old = (await service.login("ayse", PASSWORD)).access_token
        stolen = (await service.login("ayse", PASSWORD)).access_token
        assert (await service.resolve_token(old)).id == account.id

        clock.advance(minutes=10)
        fresh = await service.change_password(account.id, change())
        clock.advance(seconds=1)

        for cancelled in (old, stolen):
            with pytest.raises(NotAuthenticatedError):
                await service.resolve_token(cancelled)
        assert (await service.resolve_token(fresh.access_token)).id == account.id


async def test_a_token_made_in_the_same_second_as_the_change_is_still_good() -> None:
    """The times are whole seconds: the token that is made by the change itself must work."""
    async with fresh_database() as database, database.session() as session:
        clock = Clock()
        service, _ = build_service(session, clock)
        account = await service.register(signup())

        fresh = await service.change_password(account.id, change())  # same second, no advance

        assert (await service.resolve_token(fresh.access_token)).id == account.id


# === recognizing a token ============================================================


async def test_a_token_gives_back_who_is_asking_and_nothing_secret() -> None:
    async with fresh_database() as database, database.session() as session:
        service, _ = build_service(session)
        account = await service.register(signup())
        token = (await service.login("ayse", PASSWORD)).access_token

        user = await service.resolve_token(token)

        assert (user.id, user.username, user.plan) == (account.id, "ayse", "free")
        assert user.monthly_token_quota == 100_000
        assert "password" not in user.model_dump_json() and "$2b$" not in user.model_dump_json()


async def test_every_reason_for_refusing_a_token_gives_the_same_answer() -> None:
    async with fresh_database() as database, database.session() as session:
        clock = Clock()
        service, users = build_service(session, clock)
        account = await service.register(signup())
        good = (await service.login("ayse", PASSWORD)).access_token
        other = await service.register(signup("other"))
        gone = (await service.login("other", PASSWORD)).access_token
        await users.delete(other.id)
        off = await service.register(signup("off"))
        asleep = (await service.login("off", PASSWORD)).access_token
        await users.update(off.id, UserUpdate(is_active=False))
        forged = (
            TokenManager(
                token_config().__class__(
                    **{**token_config().__dict__, "secret": SecretStr(KEY[::-1])}
                ),
                clock=clock,
            )
            .create(account.id)
            .token
        )
        tokens = {
            "garbage": "not a token",
            "empty": "",
            "forged": forged,
            "deleted": gone,
            "off": asleep,
        }

        answers = {}
        for label, token in tokens.items():
            with pytest.raises(NotAuthenticatedError) as error:
                await service.resolve_token(token)
            answers[label] = (error.value.message, error.value.code, error.value.http_status)
        clock.advance(hours=2)
        with pytest.raises(NotAuthenticatedError) as expired:
            await service.resolve_token(good)
        answers["expired"] = (expired.value.message, expired.value.code, expired.value.http_status)

        assert set(answers.values()) == {("Not authenticated", "not_authenticated", 401)}
        assert len(answers) == 6


async def test_a_token_stops_working_when_its_time_is_over() -> None:
    async with fresh_database() as database, database.session() as session:
        clock = Clock()
        service, _ = build_service(session, clock, minutes=10)
        await service.register(signup())
        token = (await service.login("ayse", PASSWORD)).access_token

        clock.advance(minutes=9)
        assert (await service.resolve_token(token)).username == "ayse"
        clock.advance(minutes=2)
        with pytest.raises(NotAuthenticatedError):
            await service.resolve_token(token)


# === what is logged =================================================================


async def test_no_password_no_token_and_no_user_name_reaches_a_log_line(
    caplog: pytest.LogCaptureFixture,
) -> None:
    password, new_password, username = "Marker-Pass-4471-aaa", "Marker-New-8812-bbb", "markeruser"
    async with fresh_database() as database, database.session() as session:
        clock = Clock()
        service, users = build_service(session, clock)
        with caplog.at_level(logging.DEBUG):
            account = await service.register(signup(username, password))
            token = (await service.login(username, password)).access_token
            with pytest.raises(InvalidCredentialsError):
                await service.login(username, "Marker-Wrong-0001-ccc")
            with pytest.raises(InvalidCredentialsError):
                await service.login("markernobody", password)
            await service.resolve_token(token)
            with pytest.raises(NotAuthenticatedError):
                await service.resolve_token(token + "x")
            with pytest.raises(CurrentPasswordIncorrectError):
                await service.change_password(account.id, change("Marker-Wrong-0002", new_password))
            changed = await service.change_password(account.id, change(password, new_password))
            stored = await users.get(account.id)

        assert stored is not None and stored.password_hash is not None
        secrets_that_must_not_appear = (
            password,
            new_password,
            "Marker-Wrong",
            token,
            changed.access_token,
            stored.password_hash,
            username,
            "markernobody",
            "Authorization",
        )
        for secret in secrets_that_must_not_appear:
            assert secret not in caplog.text, secret
        assert f"auth_login_succeeded user_id={account.id}" in caplog.text
        assert "auth_login_failed reason=bad_password" in caplog.text
        assert "auth_login_failed reason=unknown_user" in caplog.text
        assert (
            "auth_token_rejected reason=malformed" in caplog.text or "bad_signature" in caplog.text
        )


# === the reason of a refused login is in the log (and only there) ===================


@pytest.mark.parametrize(
    ("username", "password", "reason"),
    [
        ("nobody", PASSWORD, "unknown_user"),
        ("a@b.com", PASSWORD, "unknown_user"),
        ("ayse", "the wrong password", "bad_password"),
        ("off", PASSWORD, "inactive"),
    ],
)
async def test_each_way_a_login_fails_has_its_own_code_in_the_log(
    caplog: pytest.LogCaptureFixture, username: str, password: str, reason: str
) -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)
        await service.register(signup("ayse"))
        off = await service.register(signup("off"))
        await users.update(off.id, UserUpdate(is_active=False))

        with caplog.at_level(logging.WARNING), pytest.raises(InvalidCredentialsError):
            await service.login(username, password)

    assert f"auth_login_failed reason={reason}" in caplog.text


async def test_an_account_with_a_user_name_and_no_password_is_refused_with_its_own_code(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The database does not allow this state (a CHECK), so it is made on the object, not stored."""
    from types import SimpleNamespace

    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)
        ghost = SimpleNamespace(id=uuid.uuid4(), password_hash=None, is_active=True)

        async def get_by_username(handle: str) -> object:
            return ghost

        users.get_by_username = get_by_username  # type: ignore[method-assign,assignment]

        with caplog.at_level(logging.WARNING), pytest.raises(InvalidCredentialsError):
            await service.login("ayse", PASSWORD)

    assert "auth_login_failed reason=no_password" in caplog.text


# === what is written is committed at once ===========================================


async def test_a_changed_password_is_committed_before_the_answer() -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)
        account = await service.register(signup())
        users.commit = AsyncMock(wraps=users.commit)  # type: ignore[method-assign]

        await service.change_password(account.id, change())

        users.commit.assert_awaited_once()


async def test_a_refused_password_change_commits_nothing() -> None:
    async with fresh_database() as database, database.session() as session:
        service, users = build_service(session)
        account = await service.register(signup())
        users.commit = AsyncMock(wraps=users.commit)  # type: ignore[method-assign]
        users.update = AsyncMock(wraps=users.update)  # type: ignore[method-assign]

        with pytest.raises(CurrentPasswordIncorrectError):
            await service.change_password(account.id, change(current="not it"))

        users.commit.assert_not_awaited()
        users.update.assert_not_awaited()


async def test_a_stronger_hash_is_committed_at_once_too() -> None:
    async with fresh_database() as database, database.session() as session:
        weak, _ = build_service(session, hasher=PasswordHasher(4))
        await weak.register(signup())
        strong, strong_users = build_service(session, hasher=PasswordHasher(6))
        strong_users.commit = AsyncMock(wraps=strong_users.commit)  # type: ignore[method-assign]

        await strong.login("ayse", PASSWORD)

        strong_users.commit.assert_awaited_once()
