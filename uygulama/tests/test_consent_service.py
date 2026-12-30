"""Consent in the authentication service: recorded, compared, and never invented."""

import logging
import uuid

import pytest

from app.core.exceptions import (
    InvalidCredentialsError,
    NotAuthenticatedError,
    PolicyVersionMismatchError,
    RegistrationDisabledError,
)
from app.db.models import User
from app.schemas.accounts import UserUpdate
from app.services.auth import AuthService
from tests.auth_helpers import PASSWORD, POLICY, Clock, build_service, registration, signup
from tests.db_helpers import fresh_database

pytestmark = pytest.mark.anyio

NEWER = "2027-03"


async def stored(users, user_id: uuid.UUID) -> User:  # type: ignore[no-untyped-def]
    user = await users.get(user_id)
    assert user is not None
    return user  # type: ignore[no-any-return]


# === registration records the consent ===============================================


async def test_registering_records_the_version_accepted_and_the_utc_moment() -> None:
    async with fresh_database() as db, db.session() as session:
        clock = Clock()
        service, users = build_service(session, clock)

        account = await service.register(signup())

        user = await stored(users, account.id)
        assert user.consent_policy_version == POLICY
        assert user.consent_timestamp is not None
        assert user.consent_timestamp.replace(tzinfo=clock.now.tzinfo) == clock.now
        assert account.consent_policy_version == POLICY
        assert account.consent_timestamp is not None
        assert account.consent_timestamp.replace(tzinfo=None) == user.consent_timestamp.replace(
            tzinfo=None
        )


async def test_registering_to_a_version_that_is_not_in_force_creates_nothing() -> None:
    async with fresh_database() as db, db.session() as session:
        service, users = build_service(session)

        with pytest.raises(PolicyVersionMismatchError):
            await service.register(signup(version="2020-01"))

        assert await users.count() == 0


async def test_a_closed_registration_is_refused_before_the_version_is_looked_at() -> None:
    async with fresh_database() as db, db.session() as session:
        service, users = build_service(session, registration_enabled=False)

        with pytest.raises(RegistrationDisabledError):
            await service.register(signup(version="2020-01"))

        assert await users.count() == 0


async def test_an_account_opened_by_an_operator_has_no_consent_on_record() -> None:
    async with fresh_database() as db, db.session() as session:
        service, users = build_service(session)

        account = await service.create_account(registration())

        assert (account.consent_policy_version, account.consent_timestamp) == (None, None)
        assert (await stored(users, account.id)).consent_timestamp is None


# === signing in can accept the policy ===============================================


async def test_a_login_that_carries_the_version_records_it_with_the_moment() -> None:
    async with fresh_database() as db, db.session() as session:
        clock = Clock()
        service, users = build_service(session, clock)
        account = await service.create_account(registration())
        clock.advance(hours=2)

        await service.login("ayse", PASSWORD, POLICY)

        user = await stored(users, account.id)
        assert user.consent_policy_version == POLICY
        assert user.consent_timestamp is not None
        assert user.consent_timestamp.replace(tzinfo=clock.now.tzinfo) == clock.now


async def test_a_login_without_the_version_gives_a_token_and_records_nothing() -> None:
    async with fresh_database() as db, db.session() as session:
        service, users = build_service(session)
        account = await service.create_account(registration())

        token = await service.login("ayse", PASSWORD)

        assert token.access_token
        assert (await stored(users, account.id)).consent_policy_version is None


async def test_a_login_that_carries_the_wrong_version_gets_no_token_and_records_nothing() -> None:
    async with fresh_database() as db, db.session() as session:
        service, users = build_service(session)
        account = await service.create_account(registration())

        with pytest.raises(PolicyVersionMismatchError):
            await service.login("ayse", PASSWORD, "2020-01")

        assert (await stored(users, account.id)).consent_policy_version is None


async def test_the_version_tells_nothing_to_someone_who_has_no_right_credentials() -> None:
    """A wrong password is the same 401 whatever version comes with it: no oracle."""
    async with fresh_database() as db, db.session() as session:
        service, _ = build_service(session)
        await service.create_account(registration())

        for version in (POLICY, "2020-01"):
            with pytest.raises(InvalidCredentialsError):
                await service.login("ayse", "the wrong password", version)
            with pytest.raises(InvalidCredentialsError):
                await service.login("nobody", PASSWORD, version)


# === who must consent again =========================================================


async def test_a_user_who_accepted_the_version_in_force_needs_nothing() -> None:
    async with fresh_database() as db, db.session() as session:
        service, _ = build_service(session)
        await service.register(signup())
        token = await service.login("ayse", PASSWORD)

        user = await service.resolve_token(token.access_token)

        assert user.consent_required is False
        assert service.consent_status(user).consent_required is False


async def test_a_user_with_no_consent_on_record_must_consent() -> None:
    async with fresh_database() as db, db.session() as session:
        service, _ = build_service(session)
        await service.create_account(registration())
        token = await service.login("ayse", PASSWORD)

        user = await service.resolve_token(token.access_token)
        status = service.consent_status(user)

        assert user.consent_required is True
        assert (status.accepted_policy_version, status.accepted_at) == (None, None)
        assert status.active_policy_version == POLICY and status.consent_required is True


async def test_a_changed_policy_flags_the_same_user_without_touching_their_data() -> None:
    async with fresh_database() as db, db.session() as session:
        clock = Clock()
        old, users = build_service(session, clock)
        await old.register(signup())
        token = (await old.login("ayse", PASSWORD)).access_token
        assert (await old.resolve_token(token)).consent_required is False
        before = await users.count()

        new, _ = build_service(session, clock, users=users, policy_version=NEWER)
        user = await new.resolve_token(token)

        assert user.consent_required is True
        assert user.consent_policy_version == POLICY  # what they accepted is still on record
        assert new.consent_status(user).active_policy_version == NEWER
        assert await users.count() == before


@pytest.mark.parametrize("newer", ["2027-01", "2026-10", "v2", POLICY.upper() + "x"])
async def test_any_other_version_than_the_one_in_force_is_outdated_not_only_a_greater_one(
    newer: str,
) -> None:
    async with fresh_database() as db, db.session() as session:
        service, users = build_service(session)
        await service.register(signup())
        token = (await service.login("ayse", PASSWORD)).access_token
        other, _ = build_service(session, users=users, policy_version=newer)

        assert (await other.resolve_token(token)).consent_required is True


# === accepting again ================================================================


async def test_accepting_the_new_version_replaces_the_old_one_and_clears_the_flag() -> None:
    async with fresh_database() as db, db.session() as session:
        clock = Clock()
        old, users = build_service(session, clock)
        account = await old.register(signup())
        clock.advance(days=30)  # the policy changed a month later; the user signs in again
        new, _ = build_service(session, clock, users=users, policy_version=NEWER)
        token = (await new.login("ayse", PASSWORD)).access_token
        assert (await new.resolve_token(token)).consent_required is True

        status = await new.accept_policy(account.id, NEWER)

        assert status.consent_required is False and status.accepted_policy_version == NEWER
        assert status.accepted_at == clock.now
        user = await stored(users, account.id)
        assert user.consent_policy_version == NEWER
        assert user.consent_timestamp is not None
        assert user.consent_timestamp.replace(tzinfo=clock.now.tzinfo) == clock.now
        assert (await new.resolve_token(token)).consent_required is False


async def test_only_the_version_in_force_can_be_accepted() -> None:
    async with fresh_database() as db, db.session() as session:
        service, users = build_service(session)
        account = await service.register(signup())
        before = (await stored(users, account.id)).consent_timestamp

        for version in ("2020-01", "2099-01", POLICY + "x"):
            with pytest.raises(PolicyVersionMismatchError):
                await service.accept_policy(account.id, version)

        user = await stored(users, account.id)
        assert (user.consent_policy_version, user.consent_timestamp) == (POLICY, before)


async def test_an_account_that_is_gone_cannot_accept_anything() -> None:
    async with fresh_database() as db, db.session() as session:
        service, _ = build_service(session)

        with pytest.raises(NotAuthenticatedError):
            await service.accept_policy(uuid.uuid4(), POLICY)


async def test_accepting_is_committed_before_the_answer() -> None:
    from unittest.mock import AsyncMock

    async with fresh_database() as db, db.session() as session:
        service, users = build_service(session)
        account = await service.register(signup())
        users.commit = AsyncMock(wraps=users.commit)  # type: ignore[method-assign]

        await service.accept_policy(account.id, POLICY)

        users.commit.assert_awaited_once()


# === what is logged =================================================================


async def test_the_log_says_that_consent_was_recorded_and_never_the_user_name_or_the_version(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with fresh_database() as db, db.session() as session:
        service, _ = build_service(session)
        with caplog.at_level(logging.DEBUG):
            account = await service.register(signup("ayse-marker"))
            await service.accept_policy(account.id, POLICY)
            with pytest.raises(PolicyVersionMismatchError):
                await service.accept_policy(account.id, "2020-01")

    text = "\n".join(record.getMessage() for record in caplog.records)
    assert "consent_recorded" in text and "consent_version_mismatch" in text
    assert "ayse-marker" not in text and "2020-01" not in text


# === the schema of an update ========================================================


def test_an_update_changes_the_version_and_its_time_together_or_not_at_all() -> None:
    from datetime import datetime, timezone

    moment = datetime(2026, 11, 1, tzinfo=timezone.utc)
    UserUpdate(consent_policy_version="v2", consent_timestamp=moment)
    with pytest.raises(ValueError, match="together"):
        UserUpdate(consent_policy_version="v2")
    with pytest.raises(ValueError, match="together"):
        UserUpdate(consent_timestamp=moment)
    with pytest.raises(ValueError, match="cannot be null"):
        UserUpdate(consent_policy_version=None, consent_timestamp=moment)


def test_a_new_account_with_a_version_needs_its_time_and_the_other_way_round() -> None:
    from datetime import datetime, timezone

    from app.schemas.accounts import UserCreate

    UserCreate(consent_policy_version="v1", consent_timestamp=datetime.now(timezone.utc))
    for only in (
        {"consent_policy_version": "v1"},
        {"consent_timestamp": datetime.now(timezone.utc)},
    ):
        with pytest.raises(ValueError, match="together"):
            UserCreate(**only)


def test_the_service_cannot_be_built_without_saying_which_version_is_in_force() -> None:
    with pytest.raises(TypeError):
        AuthService(None, None, None)  # type: ignore[arg-type, call-arg]
