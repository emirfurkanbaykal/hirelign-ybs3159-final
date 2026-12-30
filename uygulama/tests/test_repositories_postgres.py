"""The repositories on a real PostgreSQL: native types, the drivers' own errors, real connections.

Skipped unless ``TEST_POSTGRES_URL`` points to an EMPTY database made for the tests (see
``tests/test_db_postgres.py``): every test undoes the migrations and applies them again.
"""

import logging
import os
import uuid
from pathlib import Path

import anyio
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import text

from app.core.config import DatabaseSettings
from app.core.database import Database, DatabaseUnavailableError
from app.core.exceptions import DatabaseIntegrityError, DatabaseOperationError
from app.db.repositories import ApiKeyRepository, UsageLogRepository, UserRepository
from app.schemas.accounts import ApiKeyCreate, UsageLogCreate, UserCreate, UserUpdate
from app.services.usage import UsageService
from tests.db_helpers import at, key_hash, usage_row

URL = os.environ.get("TEST_POSTGRES_URL")
pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not URL, reason="set TEST_POSTGRES_URL to run the PostgreSQL tests"),
]
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def migrated_postgres(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert URL
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.chdir(tmp_path)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.attributes["configure_logger"] = False
    command.downgrade(config, "base")
    command.upgrade(config, "head")


def database(url: str | None = None, **options: object) -> Database:
    chosen = url or URL
    assert chosen
    return Database(DatabaseSettings(_env_file=None, database_url=SecretStr(chosen), **options))  # type: ignore[arg-type]


def key_for(owner: uuid.UUID, secret: str = "sk-one") -> ApiKeyCreate:
    return ApiKeyCreate(user_id=owner, key_prefix=secret[:8], key_hash=key_hash(secret))


# === CRUD with native types ===========================================================


async def test_the_crud_works_with_native_uuid_bigint_and_timestamps(
    migrated_postgres: None,
) -> None:
    db = database()
    async with db.session() as session:
        users, usage = UserRepository(session), UsageLogRepository(session)
        user = await users.create(UserCreate(plan="pro", monthly_token_quota=5000))
        log = await usage.create(
            UsageLogCreate(user_id=user.id, operation="cv_parse", input_tokens=7)
        )
        updated = await users.update(user.id, UserUpdate(is_active=False))

        assert isinstance(user.id, uuid.UUID) and user.created_at.tzinfo is not None
        assert updated is user and user.is_active is False and user.plan == "pro"
        assert isinstance(log.id, int) and log.id >= 1 and log.created_at.tzinfo is not None
        assert await users.delete(user.id) is True and await users.get(user.id) is None
        assert await usage.count() == 0  # the database deleted the usage with the account
    await db.dispose()


async def test_tokens_are_summed_over_a_window_of_timestamps_with_time_zone(
    migrated_postgres: None,
) -> None:
    db = database()
    async with db.session() as session:
        users, usage = UserRepository(session), UsageLogRepository(session)
        owner = await users.create(UserCreate())
        session.add_all(
            [
                usage_row(owner, at(2026, 9, 30, 23, 59, 59), input_tokens=1000),
                usage_row(owner, at(2026, 10, 1), input_tokens=10, output_tokens=1),
                usage_row(owner, at(2026, 10, 31, 23, 59, 59), input_tokens=30, output_tokens=3),
                usage_row(owner, at(2026, 11, 1), input_tokens=1000),
            ]
        )
        await session.flush()

        totals = await usage.sum_tokens(owner.id, since=at(2026, 10, 1), until=at(2026, 11, 1))

        assert (totals.input_tokens, totals.output_tokens, totals.calls) == (40, 4, 2)
    await db.dispose()


# === the drivers' own errors ==========================================================


async def test_a_duplicate_key_is_a_conflict_and_the_drivers_message_with_the_value_stays_inside(
    migrated_postgres: None, caplog: pytest.LogCaptureFixture
) -> None:
    db = database()
    async with db.session() as session:
        users, keys = UserRepository(session), ApiKeyRepository(session)
        owner = await users.create(UserCreate())
        await keys.create(key_for(owner.id))

        with caplog.at_level(logging.DEBUG), pytest.raises(DatabaseIntegrityError) as error:
            await keys.create(key_for(owner.id))

        # PostgreSQL's own message reads: Key (key_hash)=(<the hash>) already exists.
        assert key_hash("sk-one") not in caplog.text + str(error.value) + repr(error.value)
        assert "already exists" not in str(error.value) and error.value.__cause__ is None
        assert await users.count() == 0  # rolled back as a whole
        assert (await users.create(UserCreate())).id != owner.id  # and usable again
    await db.dispose()


async def test_a_missing_parent_and_a_broken_check_are_conflicts(migrated_postgres: None) -> None:
    db = database()
    async with db.session() as session:
        users = UserRepository(session)
        with pytest.raises(DatabaseIntegrityError):
            await UsageLogRepository(session).create(
                UsageLogCreate(user_id=uuid.uuid4(), operation="cv_parse")
            )
        with pytest.raises(DatabaseIntegrityError):
            await users.create(
                UserCreate.model_construct(plan="free", monthly_token_quota=-1, is_active=True)
            )
    await db.dispose()


async def test_a_wrong_password_is_unavailable_and_the_user_and_password_are_not_in_the_error(
    migrated_postgres: None, caplog: pytest.LogCaptureFixture
) -> None:
    assert URL
    head, _, rest = URL.partition("://")
    credentials, _, location = rest.rpartition("@")
    user = credentials.partition(":")[0]
    wrong = "wrong-PASSWORD-probe"
    db = database(f"{head}://{user}:{wrong}@{location}")

    async with db.session() as session:
        with caplog.at_level(logging.DEBUG), pytest.raises(DatabaseUnavailableError) as error:
            await UserRepository(session).count()  # the driver's own error, at connection time

    everything = caplog.text + str(error.value) + repr(error.value)
    assert isinstance(error.value, DatabaseOperationError) and error.value.http_status == 503
    assert wrong not in everything and f'user "{user}"' not in everything
    await db.dispose()


async def test_a_server_that_cannot_be_reached_is_unavailable(migrated_postgres: None) -> None:
    db = database("postgresql+asyncpg://probe_user:probe_pw@127.0.0.1:1/probe_db")

    async with db.session() as session:
        with pytest.raises(DatabaseUnavailableError) as error:
            await UsageLogRepository(session).count()

    assert "127.0.0.1" not in str(error.value) and "probe_" not in str(error.value)
    await db.dispose()


async def test_a_connection_that_the_server_ends_during_a_session_is_a_database_error(
    migrated_postgres: None,
) -> None:
    db, killer = database(), database()
    async with db.session() as session:
        users = UserRepository(session)
        await users.create(UserCreate())
        pid = (await session.execute(text("SELECT pg_backend_pid()"))).scalar_one()
        async with killer.session() as other:
            await other.execute(text(f"SELECT pg_terminate_backend({int(pid)})"))
        await anyio.sleep(0.3)

        with pytest.raises(DatabaseOperationError) as error:
            await users.count()

        assert str(pid) not in str(error.value)
    await db.dispose()
    await killer.dispose()


# === many at once =====================================================================


async def test_many_requests_record_usage_at_the_same_time_and_none_is_lost(
    migrated_postgres: None,
) -> None:
    db = database(db_pool_size=8)
    async with db.session() as session:
        owner = await UserRepository(session).create(UserCreate())

    async def one(number: int) -> None:
        async with db.session() as session:
            service = UsageService(UsageLogRepository(session), UserRepository(session))
            await service.record(
                UsageLogCreate(user_id=owner.id, operation="embedding", input_tokens=number)
            )

    async with anyio.create_task_group() as group:
        for number in range(1, 21):
            group.start_soon(one, number)

    async with db.session() as session:
        totals = await UsageLogRepository(session).sum_tokens(
            owner.id, since=at(2000, 1, 1), until=at(2100, 1, 1)
        )
    assert (totals.calls, totals.input_tokens) == (20, sum(range(1, 21)))
    await db.dispose()
