"""``UserRepository.erase``: a hard delete of an account and of everything tied to it."""

import logging
import uuid
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pydantic import SecretStr
from sqlalchemy import func, select, text

from app.core.config import DatabaseSettings
from app.core.database import Database
from app.core.exceptions import DatabaseIntegrityError, DatabaseOperationError
from app.db.models import ApiKey, UsageLog, User
from app.db.repositories import ApiKeyRepository, UsageLogRepository, UserRepository
from app.db.repositories.users import ErasureReport
from app.schemas.accounts import ApiKeyCreate, UsageLogCreate, UserCreate
from app.services.accounts import AccountService
from app.services.usage import UsageService
from tests.db_helpers import fresh_database, key_hash

pytestmark = pytest.mark.anyio


async def rows(session, model) -> int:  # type: ignore[no-untyped-def]
    return int((await session.execute(select(func.count()).select_from(model))).scalar_one())


async def account_with_data(session, *, logs: int = 2, secret: str = "sk-one") -> uuid.UUID:  # type: ignore[no-untyped-def]
    user = await UserRepository(session).create(UserCreate())
    key = await ApiKeyRepository(session).create(
        ApiKeyCreate(user_id=user.id, key_prefix=secret[:8], key_hash=key_hash(secret))
    )
    usage = UsageLogRepository(session)
    for number in range(logs):
        await usage.create(
            UsageLogCreate(
                user_id=user.id, api_key_id=key.id if number == 0 else None, operation="cv_parse"
            )
        )
    await session.commit()
    return user.id


# === what it removes ===============================================================


async def test_the_account_its_keys_and_its_logs_are_all_removed_and_counted() -> None:
    async with fresh_database() as db, db.session() as session:
        owner = await account_with_data(session, logs=4)

        report = await UserRepository(session).erase(owner)
        await session.commit()

        assert report == ErasureReport(api_keys=1, usage_logs=4)
        assert [await rows(session, m) for m in (User, ApiKey, UsageLog)] == [0, 0, 0]


async def test_another_account_is_not_touched() -> None:
    async with fresh_database() as db, db.session() as session:
        first = await account_with_data(session, logs=2, secret="sk-first")
        second = await account_with_data(session, logs=3, secret="sk-second")

        await UserRepository(session).erase(first)
        await session.commit()

        assert await session.get(User, second) is not None
        assert (await rows(session, ApiKey), await rows(session, UsageLog)) == (1, 3)
        assert await session.get(User, first) is None


async def test_an_account_with_nothing_attached_is_removed_with_zero_counts() -> None:
    async with fresh_database() as db, db.session() as session:
        user = await UserRepository(session).create(UserCreate())

        report = await UserRepository(session).erase(user.id)

        assert report == ErasureReport(api_keys=0, usage_logs=0)
        assert await session.get(User, user.id) is None


async def test_an_account_that_does_not_exist_gives_none_and_changes_nothing() -> None:
    async with fresh_database() as db, db.session() as session:
        owner = await account_with_data(session)

        assert await UserRepository(session).erase(uuid.uuid4()) is None

        assert [await rows(session, m) for m in (User, ApiKey, UsageLog)] == [1, 1, 2]
        assert await session.get(User, owner) is not None


async def test_the_erasure_waits_for_the_commit_and_a_rollback_undoes_it() -> None:
    async with fresh_database() as db, db.session() as session:
        owner = await account_with_data(session)

        await UserRepository(session).erase(owner)
        await UserRepository(session).rollback()

        assert [await rows(session, m) for m in (User, ApiKey, UsageLog)] == [1, 1, 2]


# === it does not depend on the database's cascade ==================================


async def test_it_erases_everything_even_where_the_database_does_not_enforce_foreign_keys(
    tmp_path: Path,
) -> None:
    """SQLite ignores ``ON DELETE CASCADE`` unless asked: the repository must not rely on it."""
    url = SecretStr(f"sqlite+aiosqlite:///{tmp_path / 'nofk.db'}")
    db = Database(DatabaseSettings(_env_file=None, database_url=url))
    try:
        from app.core.database import Base

        async with db.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
            await connection.execute(text("PRAGMA foreign_keys=OFF"))
        async with db.session() as session:
            await session.execute(text("PRAGMA foreign_keys=OFF"))
            owner = await account_with_data(session, logs=3)
            await session.execute(text("PRAGMA foreign_keys=OFF"))
            assert (await session.execute(text("PRAGMA foreign_keys"))).scalar_one() == 0

            await UserRepository(session).erase(owner)
            await session.commit()

            assert [await rows(session, m) for m in (User, ApiKey, UsageLog)] == [0, 0, 0]
    finally:
        await db.dispose()


async def test_it_refuses_and_rolls_back_when_a_row_of_the_account_would_be_left(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async with fresh_database() as db, db.session() as session:
        owner = await account_with_data(session)
        monkeypatch.setattr(UserRepository, "_rows_left", AsyncMock(return_value=1))

        with caplog.at_level(logging.ERROR), pytest.raises(DatabaseOperationError) as raised:
            await UserRepository(session).erase(owner)

        assert "completely" in str(raised.value)
        assert [await rows(session, m) for m in (User, ApiKey, UsageLog)] == [1, 1, 2]
        assert str(owner) not in caplog.text


async def test_the_verification_counts_the_three_tables_by_the_account() -> None:
    async with fresh_database() as db, db.session() as session:
        first = await account_with_data(session, logs=2, secret="sk-first")
        second = await account_with_data(session, logs=1, secret="sk-second")
        repository = UserRepository(session)

        assert await repository._rows_left(first) == 1 + 1 + 2
        assert await repository._rows_left(second) == 1 + 1 + 1
        assert await repository._rows_left(uuid.uuid4()) == 0


async def test_a_database_failure_is_a_domain_error_with_a_fixed_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sqlalchemy.exc import OperationalError

    async with fresh_database() as db, db.session() as session:
        owner = await account_with_data(session)

        async def broken(*_a: object, **_k: object) -> None:
            raise OperationalError(
                "DELETE FROM users WHERE id = 'secret-value'", {}, Exception("x")
            )

        monkeypatch.setattr(session, "execute", broken)
        with pytest.raises(DatabaseOperationError) as raised:
            await UserRepository(session).erase(owner)

        assert str(raised.value) == "The database operation failed (erase)"
        assert "secret-value" not in str(raised.value)


# === nothing is orphaned afterwards ================================================


async def test_a_usage_log_for_an_erased_account_cannot_be_written_so_none_is_orphaned() -> None:
    async with fresh_database() as db, db.session() as session:
        owner = await account_with_data(session)
        await UserRepository(session).erase(owner)
        await session.commit()

        with pytest.raises(DatabaseIntegrityError):
            await UsageLogRepository(session).create(
                UsageLogCreate(user_id=owner, operation="cv_parse")
            )

        assert await rows(session, UsageLog) == 0


async def test_an_operation_in_flight_when_the_account_goes_is_not_failed_and_leaves_no_row() -> (
    None
):
    """The cost of a call cannot be recorded for an account that is gone: it is dropped."""
    async with fresh_database() as db, db.session() as session:
        owner = await account_with_data(session)
        await UserRepository(session).erase(owner)
        await session.commit()
        service = UsageService(UsageLogRepository(session), UserRepository(session))

        async with service.track("cv_parse", owner) as meter:
            meter.add(model="m", input_tokens=5, output_tokens=1)

        assert await rows(session, UsageLog) == 0


# === the service ===================================================================


async def test_the_service_commits_and_the_erasure_survives_a_new_session() -> None:
    async with fresh_database() as db:
        async with db.session() as session:
            owner = await account_with_data(session)
        async with db.session() as session:
            await AccountService(UserRepository(session)).delete_account(owner)
        async with db.session() as other:
            assert [await rows(other, m) for m in (User, ApiKey, UsageLog)] == [0, 0, 0]


async def test_the_service_says_not_authenticated_for_an_account_that_is_gone() -> None:
    from app.core.exceptions import NotAuthenticatedError

    async with fresh_database() as db, db.session() as session:
        with pytest.raises(NotAuthenticatedError):
            await AccountService(UserRepository(session)).delete_account(uuid.uuid4())


async def test_the_service_does_not_commit_when_the_repository_fails() -> None:
    repository = AsyncMock(spec=UserRepository)
    repository.erase.side_effect = DatabaseOperationError("The database operation failed (erase)")

    with pytest.raises(DatabaseOperationError):
        await AccountService(repository).delete_account(uuid.uuid4())

    repository.commit.assert_not_awaited()
