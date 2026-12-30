"""When the database fails: roll back, raise a domain error, reveal nothing of the data."""

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from unittest.mock import MagicMock, create_autospec

import pytest
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import DatabaseUnavailableError
from app.core.exceptions import DatabaseIntegrityError, DatabaseOperationError
from app.db.repositories import ApiKeyRepository, UsageLogRepository, UserRepository
from app.schemas.accounts import (
    ApiKeyCreate,
    UsageLogCreate,
    UserCreate,
    UserUpdate,
)
from tests.db_helpers import fresh_database, key_hash

pytestmark = pytest.mark.anyio

SECRET = "SECRET-VALUE-4711"
STATEMENT = f"INSERT INTO users (plan) VALUES ('{SECRET}')"
UID = uuid.uuid4()
NOW = datetime(2026, 10, 15, tzinfo=timezone.utc)


def operational_error() -> OperationalError:
    return OperationalError(STATEMENT, {"plan": SECRET}, Exception(f"disk I/O error near {SECRET}"))


def stub_session(**failures: BaseException) -> MagicMock:
    """A session whose named methods fail (and which has an instance to find, change, delete)."""
    session: MagicMock = create_autospec(AsyncSession, instance=True)
    session.get.return_value = MagicMock(name="a row")
    for name, error in failures.items():
        getattr(session, name).side_effect = error
    return session


# --- every operation, one failure each ----------------------------------------------------------


async def do_get(users: UserRepository) -> object:
    return await users.get(UID)


async def do_get_multi(users: UserRepository) -> object:
    return await users.get_multi()


async def do_count(users: UserRepository) -> object:
    return await users.count()


async def do_create(users: UserRepository) -> object:
    return await users.create(UserCreate())


async def do_update(users: UserRepository) -> object:
    return await users.update(UID, UserUpdate(plan="pro"))


async def do_delete(users: UserRepository) -> object:
    return await users.delete(UID)


async def do_commit(users: UserRepository) -> object:
    await users.commit()
    return None


async def do_list_active(users: UserRepository) -> object:
    return await users.list_active()


async def do_count_active(users: UserRepository) -> object:
    return await users.count_active()


# operation name (as in the message) -> the call, and the session method that fails for it
OPERATIONS: list[tuple[str, Callable[[UserRepository], Awaitable[object]], str]] = [
    ("get", do_get, "get"),
    ("get_multi", do_get_multi, "execute"),
    ("count", do_count, "execute"),
    ("create", do_create, "flush"),
    ("update", do_update, "flush"),
    ("delete", do_delete, "delete"),
    ("commit", do_commit, "commit"),
    ("list_active", do_list_active, "execute"),
    ("count_active", do_count_active, "execute"),
]


@pytest.mark.parametrize(("operation", "call", "failing"), OPERATIONS)
async def test_a_database_failure_rolls_back_and_becomes_a_domain_error(
    operation: str, call: Callable[[UserRepository], Awaitable[object]], failing: str
) -> None:
    session = stub_session(**{failing: operational_error()})

    with pytest.raises(DatabaseOperationError) as error:
        await call(UserRepository(session))

    session.rollback.assert_awaited_once()
    assert error.value.message == f"The database operation failed ({operation})"
    assert (error.value.code, error.value.http_status) == ("database_error", 500)


@pytest.mark.parametrize(("operation", "call", "failing"), OPERATIONS)
async def test_nothing_of_the_statement_the_values_or_the_drivers_message_gets_out(
    operation: str,
    call: Callable[[UserRepository], Awaitable[object]],
    failing: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    session = stub_session(**{failing: operational_error()})

    with caplog.at_level(logging.DEBUG), pytest.raises(DatabaseOperationError) as error:
        await call(UserRepository(session))

    everything = caplog.text + str(error.value) + repr(error.value)
    assert SECRET not in everything and "INSERT" not in everything and "disk I/O" not in everything
    assert error.value.__cause__ is None and error.value.__suppress_context__
    assert (
        f"database_operation_failed repository=UserRepository operation={operation} "
        "error_type=OperationalError" in caplog.text
    )


async def sum_tokens(session: AsyncSession) -> object:
    return await UsageLogRepository(session).sum_tokens(UID, since=NOW, until=NOW)


async def usage_for_user(session: AsyncSession) -> object:
    return await UsageLogRepository(session).list_for_user(UID)


async def delete_old_usage(session: AsyncSession) -> object:
    return await UsageLogRepository(session).purge_old_logs(NOW)


async def key_by_hash(session: AsyncSession) -> object:
    return await ApiKeyRepository(session).get_by_hash(key_hash())


async def keys_for_user(session: AsyncSession) -> object:
    return await ApiKeyRepository(session).list_for_user(UID)


@pytest.mark.parametrize(
    ("call", "operation"),
    [
        (sum_tokens, "sum_tokens"),
        (usage_for_user, "list_for_user"),
        (delete_old_usage, "purge_old_logs"),
        (key_by_hash, "get_by_hash"),
        (keys_for_user, "list_for_user"),
    ],
)
async def test_the_other_repositories_fail_the_same_way(
    call: Callable[[AsyncSession], Awaitable[object]], operation: str
) -> None:
    session = stub_session(execute=operational_error())

    with pytest.raises(DatabaseOperationError) as error:
        await call(session)

    session.rollback.assert_awaited_once()
    assert str(error.value) == f"The database operation failed ({operation})"


# --- what kind of failure --------------------------------------------------------------------


def integrity_error() -> IntegrityError:
    return IntegrityError(
        STATEMENT, {"plan": SECRET}, Exception(f"Key (plan)=({SECRET}) already exists")
    )


async def test_a_broken_rule_is_a_conflict_which_is_still_a_database_operation_error() -> None:
    session = stub_session(flush=integrity_error())

    with pytest.raises(DatabaseIntegrityError) as error:
        await UserRepository(session).create(UserCreate())

    assert isinstance(error.value, DatabaseOperationError)
    assert (error.value.code, error.value.http_status) == ("database_conflict", 409)
    assert SECRET not in str(error.value) and "already exists" not in str(error.value)
    session.rollback.assert_awaited_once()


@pytest.mark.parametrize(
    "failure",
    [
        DBAPIError(
            STATEMENT, {}, Exception("server closed the connection"), connection_invalidated=True
        ),
        OSError(f"Connect call failed ('127.0.0.1', 5432) {SECRET}"),
        ConnectionRefusedError(SECRET),
    ],
)
async def test_a_lost_connection_is_unavailable_which_is_still_a_database_operation_error(
    failure: Exception,
) -> None:
    session = stub_session(execute=failure)

    with pytest.raises(DatabaseUnavailableError) as error:
        await UserRepository(session).count()

    assert isinstance(error.value, DatabaseOperationError) and error.value.http_status == 503
    assert SECRET not in str(error.value) and "127.0.0.1" not in str(error.value)
    session.rollback.assert_awaited_once()


def driver_error(module: str, name: str, sqlstate: str | None = None) -> Exception:
    """An exception of a driver (not SQLAlchemy's), as ``asyncpg`` raises when it cannot log in."""
    kind = type(name, (Exception,), {"__module__": module, "sqlstate": sqlstate})
    error: Exception = kind(f'password authentication failed for user "{SECRET}"')
    return error


@pytest.mark.parametrize(
    ("sqlstate", "expected"),
    [
        ("28P01", DatabaseUnavailableError),
        ("08006", DatabaseUnavailableError),
        ("57P03", DatabaseUnavailableError),
        ("42P01", DatabaseOperationError),
        (None, DatabaseOperationError),
    ],
)
async def test_a_drivers_own_exception_is_a_database_failure_too(
    sqlstate: str | None, expected: type[Exception]
) -> None:
    session = stub_session(
        execute=driver_error("asyncpg.exceptions", "InvalidPasswordError", sqlstate)
    )

    with pytest.raises(DatabaseOperationError) as error:
        await UserRepository(session).count()

    assert type(error.value) is expected and SECRET not in str(error.value)


@pytest.mark.parametrize(
    "failure", [TypeError("a bug"), ValueError("a bug"), KeyError("a bug"), RuntimeError(SECRET)]
)
async def test_a_bug_in_the_caller_is_not_hidden_as_a_database_failure(failure: Exception) -> None:
    session = stub_session(execute=failure)

    with pytest.raises(type(failure)):
        await UserRepository(session).count()

    session.rollback.assert_not_awaited()


async def test_a_cancelled_task_is_not_turned_into_a_database_error() -> None:
    session = stub_session(execute=asyncio.CancelledError())

    with pytest.raises(asyncio.CancelledError):
        await UserRepository(session).count()


async def test_a_failing_rollback_does_not_hide_the_failure_that_caused_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    session = stub_session(flush=operational_error(), rollback=OSError(f"connection lost {SECRET}"))

    with caplog.at_level(logging.WARNING), pytest.raises(DatabaseOperationError) as error:
        await UserRepository(session).create(UserCreate())

    assert error.value.message == "The database operation failed (create)"
    assert "database_rollback_failed repository=UserRepository error_type=OSError" in caplog.text
    assert SECRET not in caplog.text


async def test_an_error_that_is_already_a_domain_error_passes_through_untouched() -> None:
    session = stub_session(execute=DatabaseUnavailableError("The database is not available"))

    with pytest.raises(DatabaseUnavailableError, match="not available"):
        await UserRepository(session).count()

    session.rollback.assert_not_awaited()


# --- the real database ---------------------------------------------------------------------------


async def test_a_real_violation_rolls_back_the_whole_unit_of_work_and_the_session_works_again() -> (
    None
):
    async with fresh_database() as database, database.session() as session:
        users, keys = UserRepository(session), ApiKeyRepository(session)
        owner = await users.create(UserCreate())
        await keys.create(
            ApiKeyCreate(user_id=owner.id, key_prefix="sk-twice", key_hash=key_hash("sk-twice"))
        )
        assert await users.count() == 1

        with pytest.raises(DatabaseIntegrityError):
            await keys.create(
                ApiKeyCreate(user_id=owner.id, key_prefix="sk-twice", key_hash=key_hash("sk-twice"))
            )

        assert await users.count() == 0  # the unit of work was rolled back as a whole
        assert (await users.create(UserCreate())).id != owner.id  # and the session works again


async def test_a_usage_log_without_its_account_is_a_conflict() -> None:
    async with fresh_database() as database, database.session() as session:
        with pytest.raises(DatabaseIntegrityError) as error:
            await UsageLogRepository(session).create(
                UsageLogCreate(user_id=UID, operation="cv_parse")
            )

        assert str(UID) not in str(error.value)


async def test_an_api_key_without_its_account_is_a_conflict() -> None:
    async with fresh_database() as database, database.session() as session:
        key = ApiKeyCreate(user_id=UID, key_prefix="sk-", key_hash=key_hash())

        with pytest.raises(DatabaseIntegrityError) as error:
            await ApiKeyRepository(session).create(key)

        assert str(UID) not in str(error.value)


async def test_a_rule_of_the_database_that_the_schema_would_have_caught_is_a_conflict_too() -> None:
    """Schemas are checked first; this is the second line: a value that got past them."""
    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)

        with pytest.raises(DatabaseIntegrityError):
            await users.create(
                UserCreate.model_construct(plan="free", monthly_token_quota=-1, is_active=True)
            )

        assert await users.count() == 0


async def test_a_failed_commit_is_rolled_back_and_reported() -> None:
    session = stub_session(commit=operational_error())

    with pytest.raises(DatabaseOperationError, match=r"\(commit\)"):
        await UserRepository(session).commit()

    session.rollback.assert_awaited_once()
