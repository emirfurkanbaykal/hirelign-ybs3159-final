"""The same guarantees on a real PostgreSQL (asyncpg).

Skipped unless ``TEST_POSTGRES_URL`` points to an EMPTY database made for the tests, for example

    TEST_POSTGRES_URL=postgresql+asyncpg://user:password@localhost:5432/cookiez_test

Every test starts by undoing all the migrations (``alembic downgrade base``) and applying them
again: never aim it at a database that holds data you want to keep.
"""

import logging
import os
import time
import traceback
import uuid
from collections.abc import Callable
from functools import partial
from pathlib import Path

import anyio
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import delete, inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.core.config import DatabaseSettings
from app.core.database import Database, DatabaseUnavailableError
from app.db.audit import audit_connection
from app.db.migrations import schema_status
from app.db.models import ApiKey, UsageLog, User
from tests.db_helpers import key_hash, make_key, make_usage, make_user

URL = os.environ.get("TEST_POSTGRES_URL")
pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not URL, reason="set TEST_POSTGRES_URL to run the PostgreSQL tests"),
]
ROOT = Path(__file__).resolve().parent.parent


async def alembic(function: Callable[..., None], config: Config, *arguments: str) -> None:
    """Run an Alembic command in a thread: it starts its own event loop, so it cannot be called
    from inside one (from the command line, which is how it is used, this does not arise)."""
    await anyio.to_thread.run_sync(partial(function, config, *arguments))


def alembic_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Config:
    assert URL
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.chdir(tmp_path)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.attributes["configure_logger"] = False
    return config


@pytest.fixture
def config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Config:
    configuration = alembic_config(monkeypatch, tmp_path)
    command.downgrade(configuration, "base")
    command.upgrade(configuration, "head")
    return configuration


def database(**options: object) -> Database:
    assert URL
    return Database(DatabaseSettings(_env_file=None, database_url=SecretStr(URL), **options))  # type: ignore[arg-type]


# === the migrations ===================================================================


async def test_the_migration_creates_the_schema_and_the_models_match_it(config: Config) -> None:
    db = database()
    async with db.engine.connect() as connection:
        tables = set(await connection.run_sync(lambda c: inspect(c).get_table_names()))
        version = (
            await connection.execute(text("SELECT version_num FROM alembic_version"))
        ).scalar_one()

    assert tables == {"users", "api_keys", "usage_logs", "alembic_version"} and version == "004"
    await alembic(command.check, config)  # no drift between the models and the migrated PostgreSQL
    await db.dispose()


async def test_the_real_schema_has_no_column_that_could_hold_a_document(config: Config) -> None:
    db = database()
    async with db.engine.connect() as connection:
        assert await connection.run_sync(audit_connection) == []
        types = (
            (
                await connection.execute(
                    text(
                        "SELECT DISTINCT data_type FROM information_schema.columns "
                        "WHERE table_schema = 'public' AND table_name <> 'alembic_version'"
                    )
                )
            )
            .scalars()
            .all()
        )

    assert set(types) <= {
        "uuid",
        "character varying",
        "bigint",
        "integer",
        "boolean",
        "timestamp with time zone",
    }
    await db.dispose()


async def test_downgrade_removes_everything_and_upgrade_brings_it_back(config: Config) -> None:
    await alembic(command.downgrade, config, "base")
    db = database()
    assert await schema_status(db) == "unmigrated"

    await alembic(command.upgrade, config, "head")

    assert await schema_status(db) == "current"
    await db.dispose()


# === the models on PostgreSQL =========================================================


async def test_accounts_keys_and_usage_work_with_native_types(config: Config) -> None:
    db = database()
    async with db.session() as session:
        user = make_user()
        session.add_all(
            [user, make_key(user), make_usage(user, input_tokens=120, output_tokens=30)]
        )
    async with db.session() as session:
        stored = (await session.execute(select(User))).scalar_one()
        usage = (await session.execute(select(UsageLog))).scalar_one()

    assert isinstance(stored.id, uuid.UUID) and stored.created_at.tzinfo is not None
    assert (stored.plan, stored.is_active) == ("free", True) and usage.id >= 1
    await db.dispose()


def a_negative_quota(user: User) -> list[object]:
    user.monthly_token_quota = -1
    return [user]


def the_same_key_twice(user: User) -> list[object]:
    return [user, make_key(user, "sk-a"), make_key(user, "sk-a")]


def an_operation_that_is_free_text(user: User) -> list[object]:
    return [user, make_usage(user, operation="a resume")]


def a_negative_duration(user: User) -> list[object]:
    return [user, make_usage(user, duration_ms=-5)]


def a_key_that_is_not_a_hash(user: User) -> list[object]:
    return [user, ApiKey(user_id=user.id, key_prefix="sk-", key_hash="not-a-hash")]


BREAKING_ROWS = [
    (a_negative_quota, "monthly_token_quota_non_negative"),
    (the_same_key_twice, "uq_api_keys_key_hash"),
    (an_operation_that_is_free_text, "operation_is_known"),
    (a_negative_duration, "duration_ms_non_negative"),
    (a_key_that_is_not_a_hash, "key_hash_is_sha256_hex"),
]


@pytest.mark.parametrize(("rows", "constraint"), BREAKING_ROWS)
async def test_the_constraints_hold_on_postgresql(
    config: Config, rows: Callable[[User], list[object]], constraint: str
) -> None:
    db = database()

    with pytest.raises(IntegrityError, match=constraint):
        async with db.session() as session:
            session.add_all(rows(make_user()))

    assert key_hash("x") and await schema_status(db) == "current"
    await db.dispose()


async def test_deleting_an_account_deletes_its_keys_and_usage_on_postgresql(config: Config) -> None:
    db = database()
    async with db.session() as session:
        user = make_user()
        session.add_all([user, make_key(user), make_usage(user)])
    async with db.session() as session:
        await session.execute(delete(User).where(User.id == user.id))
    async with db.session() as session:
        remaining = [
            (await session.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one()
            for table in ("users", "api_keys", "usage_logs")
        ]

    assert remaining == [0, 0, 0]
    await db.dispose()


# === asynchronous I/O on a real server ================================================


async def test_eight_slow_queries_run_at_the_same_time_not_one_after_the_other(
    config: Config,
) -> None:
    db = database(db_pool_size=8)

    async def slow() -> None:
        async with db.session() as session:
            await session.execute(text("SELECT pg_sleep(0.4)"))

    started = time.perf_counter()
    async with anyio.create_task_group() as group:
        for _ in range(8):
            group.start_soon(slow)
    elapsed = time.perf_counter() - started

    assert elapsed < 1.6  # one after the other it would take 3.2 s
    await db.dispose()


async def test_the_event_loop_keeps_running_during_a_slow_query(config: Config) -> None:
    db = database()
    ticks = 0

    async def ticker() -> None:
        nonlocal ticks
        while True:
            await anyio.sleep(0.01)
            ticks += 1

    async with anyio.create_task_group() as group:
        group.start_soon(ticker)
        async with db.session() as session:
            await session.execute(text("SELECT pg_sleep(0.5)"))
        group.cancel_scope.cancel()

    assert ticks >= 25
    await db.dispose()


async def test_a_dead_connection_is_replaced_not_handed_out(config: Config) -> None:
    db = database(db_pool_size=1, db_max_overflow=0)
    async with db.session() as session:
        pid = (await session.execute(text("SELECT pg_backend_pid()"))).scalar_one()
    async with db.session() as session:
        # another connection ends the pooled one (what a restart or a firewall does)
        killer = database()
        async with killer.session() as other:
            await other.execute(text(f"SELECT pg_terminate_backend({int(pid)})"))
        await killer.dispose()
        await anyio.sleep(0.3)
    async with db.session() as session:
        assert (
            await session.execute(text("SELECT 1"))
        ).scalar_one() == 1  # pool_pre_ping replaced it
    await db.dispose()


# === secrets ==========================================================================


async def test_a_wrong_password_is_reported_without_the_password_or_the_url(
    config: Config, caplog: pytest.LogCaptureFixture
) -> None:
    assert URL
    head, _, rest = URL.partition("://")
    credentials, _, location = rest.rpartition("@")
    user = credentials.partition(":")[0]
    wrong = "wrong-PASSWORD-probe"
    db = Database(
        DatabaseSettings(
            _env_file=None, database_url=SecretStr(f"{head}://{user}:{wrong}@{location}")
        )
    )

    with caplog.at_level(logging.DEBUG), pytest.raises(DatabaseUnavailableError) as error:
        await db.check()

    everything = caplog.text + str(error.value) + "".join(traceback.format_exception(error.value))
    real_password = credentials.partition(":")[2]
    assert wrong not in everything and (not real_password or real_password not in everything)
    assert (
        location.split("/")[0] not in everything
        and "database_unavailable database=postgresql+asyncpg" in caplog.text
    )
    await db.dispose()
