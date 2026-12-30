"""The asynchronous engine, the session context manager, and what the connection never reveals."""

import logging
import sqlite3
import traceback
from pathlib import Path

import anyio
import pytest
from pydantic import SecretStr
from sqlalchemy import Column, Integer, MetaData, String, Table, insert, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.pool import NullPool, StaticPool

from app.core.config import DatabaseSettings
from app.core.database import (
    Base,
    Database,
    DatabaseUnavailableError,
    create_engine,
    create_session_factory,
)
from app.core.logging_config import configure_logging

pytestmark = pytest.mark.anyio

PASSWORD = "hunter2-SECRET-password"
POSTGRES = f"postgresql+asyncpg://probe_user:{PASSWORD}@db.internal:5432/probe_db"
UNREACHABLE = f"postgresql+asyncpg://probe_user:{PASSWORD}@127.0.0.1:1/probe_db"
NOTES = Table(
    "notes", MetaData(), Column("id", Integer, primary_key=True), Column("label", String(20))
)


def db_settings(url: str, **options: object) -> DatabaseSettings:
    return DatabaseSettings(_env_file=None, database_url=SecretStr(url), **options)  # type: ignore[arg-type]


def sqlite_file(tmp_path: Path) -> DatabaseSettings:
    return db_settings(f"sqlite+aiosqlite:///{tmp_path / 'data' / 'test.db'}")


async def with_notes(database: Database) -> Database:
    async with database.engine.begin() as connection:
        await connection.run_sync(NOTES.metadata.create_all)
    return database


# === the engine is asynchronous =======================================================


def test_the_engine_is_an_asynchronous_engine(tmp_path: Path) -> None:
    engine = create_engine(sqlite_file(tmp_path))

    assert isinstance(engine, AsyncEngine) and engine.dialect.is_async
    assert engine.dialect.driver == "aiosqlite"


def test_the_postgres_engine_uses_asyncpg_and_the_pool_settings() -> None:
    engine = create_engine(
        db_settings(
            POSTGRES,
            db_pool_size=7,
            db_max_overflow=3,
            db_pool_timeout_seconds=12.5,
            db_pool_recycle_seconds=600,
        )
    )

    assert (
        engine.dialect.is_async
        and engine.dialect.driver == "asyncpg"
        and engine.dialect.name == "postgresql"
    )
    pool = engine.sync_engine.pool
    assert (pool.size(), pool._max_overflow, pool._timeout, pool._recycle) == (7, 3, 12.5, 600)  # type: ignore[attr-defined]
    assert pool._pre_ping is True


def test_the_application_pools_its_connections_and_a_migration_does_not(tmp_path: Path) -> None:
    for url in (POSTGRES, f"sqlite+aiosqlite:///{tmp_path / 'x.db'}"):
        serving = create_engine(db_settings(url))
        migrating = create_engine(db_settings(url), for_migrations=True)

        assert not isinstance(serving.sync_engine.pool, NullPool), url
        assert isinstance(migrating.sync_engine.pool, NullPool), url  # open, run, close: no pool


def test_creating_the_engine_does_not_connect() -> None:
    create_engine(db_settings(UNREACHABLE))  # no exception: nothing is opened until it is used


def test_statements_are_not_echoed_and_their_values_are_kept_out_of_errors() -> None:
    engine = create_engine(db_settings(POSTGRES))

    assert engine.echo is False and engine.sync_engine.hide_parameters is True


async def test_a_sqlite_file_database_creates_its_folder_and_enforces_foreign_keys(
    tmp_path: Path,
) -> None:
    database = Database(sqlite_file(tmp_path))

    async with database.engine.connect() as connection:
        enforced = (await connection.execute(text("PRAGMA foreign_keys"))).scalar_one()

    assert (tmp_path / "data").is_dir() and enforced == 1
    await database.dispose()


async def test_an_in_memory_database_keeps_its_data_between_sessions() -> None:
    database = await with_notes(Database(db_settings("sqlite+aiosqlite:///:memory:")))
    assert isinstance(database.engine.pool, StaticPool)

    async with database.session() as session:
        await session.execute(insert(NOTES).values(label="kept"))
    async with database.session() as session:
        labels = (await session.execute(select(NOTES.c.label))).scalars().all()

    assert labels == ["kept"]
    await database.dispose()


async def test_the_session_factory_keeps_objects_usable_after_a_commit(tmp_path: Path) -> None:
    factory = create_session_factory(create_engine(sqlite_file(tmp_path)))

    assert factory.kw["expire_on_commit"] is False and factory.class_ is AsyncSession


# === the session context manager ======================================================


async def test_a_session_commits_when_its_block_ends(tmp_path: Path) -> None:
    database = await with_notes(Database(sqlite_file(tmp_path)))

    async with database.session() as session:
        await session.execute(insert(NOTES).values(label="saved"))
    async with database.session() as session:
        assert (await session.execute(select(NOTES.c.label))).scalars().all() == ["saved"]
    await database.dispose()


async def test_a_session_rolls_back_and_raises_again_when_its_block_fails(tmp_path: Path) -> None:
    database = await with_notes(Database(sqlite_file(tmp_path)))

    with pytest.raises(ValueError, match="boom"):
        async with database.session() as session:
            await session.execute(insert(NOTES).values(label="never"))
            raise ValueError("boom")

    async with database.session() as session:
        assert (await session.execute(select(NOTES.c.label))).scalars().all() == []
    await database.dispose()


async def test_a_failed_statement_rolls_back_the_whole_unit_of_work(tmp_path: Path) -> None:
    database = await with_notes(Database(sqlite_file(tmp_path)))

    with pytest.raises(IntegrityError):
        async with database.session() as session:
            await session.execute(insert(NOTES).values(id=1, label="first"))
            await session.execute(insert(NOTES).values(id=1, label="same id again"))

    async with database.session() as session:
        assert (await session.execute(select(NOTES.c.label))).scalars().all() == []
    await database.dispose()


async def test_a_session_is_closed_and_its_connection_returned(tmp_path: Path) -> None:
    database = await with_notes(Database(sqlite_file(tmp_path)))

    async with database.session() as session:
        await session.execute(select(NOTES.c.id))
        assert database.engine.pool.checkedout() == 1  # type: ignore[attr-defined]
    assert database.engine.pool.checkedout() == 0  # type: ignore[attr-defined]
    with pytest.raises(ValueError):
        async with database.session():
            raise ValueError
    assert database.engine.pool.checkedout() == 0  # type: ignore[attr-defined]
    await database.dispose()


async def test_a_cancelled_task_does_not_commit_and_does_not_leak_a_connection(
    tmp_path: Path,
) -> None:
    database = await with_notes(Database(sqlite_file(tmp_path)))

    async def work() -> None:
        async with database.session() as session:
            await session.execute(insert(NOTES).values(label="cancelled"))
            await anyio.sleep(10)

    with anyio.move_on_after(0.2):
        await work()

    async with database.session() as session:
        assert (await session.execute(select(NOTES.c.label))).scalars().all() == []
    assert database.engine.pool.checkedout() == 0  # type: ignore[attr-defined]
    await database.dispose()


async def test_sessions_are_independent_units_of_work(tmp_path: Path) -> None:
    database = await with_notes(Database(sqlite_file(tmp_path)))

    async with database.session() as first:
        await first.execute(insert(NOTES).values(label="one"))
        async with database.session() as second:
            seen = (await second.execute(select(NOTES.c.label))).scalars().all()

    assert seen == []  # the first session had not committed yet
    await database.dispose()


# === asynchronous I/O: the event loop stays free ======================================

HEAVY = (
    "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c WHERE x < 3000000) "
    "SELECT count(*) FROM c"
)


async def ticks_while(work: object) -> int:
    ticks = 0

    async def ticker() -> None:
        nonlocal ticks
        while True:
            await anyio.sleep(0.01)
            ticks += 1

    async with anyio.create_task_group() as group:
        group.start_soon(ticker)
        await work  # type: ignore[misc]
        group.cancel_scope.cancel()
    return ticks


async def test_a_slow_query_does_not_block_the_event_loop(tmp_path: Path) -> None:
    database = Database(sqlite_file(tmp_path))

    async def heavy() -> int:
        async with database.session() as session:
            return int((await session.execute(text(HEAVY))).scalar_one())

    ticks = await ticks_while(heavy())

    assert ticks >= 15  # a ~0.5 s query, and the loop kept running throughout
    await database.dispose()


async def test_the_same_query_with_a_blocking_driver_would_have_blocked_the_loop() -> None:
    """The control of the test above: it can tell a blocked loop from a free one."""

    async def blocking() -> None:
        sqlite3.connect(":memory:").execute(HEAVY).fetchone()

    assert await ticks_while(blocking()) <= 2


# === the connection is a secret =======================================================


def test_the_database_describes_itself_without_the_url() -> None:
    database = Database(db_settings(POSTGRES))

    for text_ in (database.describe(), repr(database), str(database)):
        assert PASSWORD not in text_ and "db.internal" not in text_ and "probe_" not in text_
    assert (
        database.describe() == "postgresql+asyncpg"
        and repr(database) == "Database(postgresql+asyncpg)"
    )


async def test_an_unreachable_database_is_reported_without_the_url_anywhere(
    caplog: pytest.LogCaptureFixture,
) -> None:
    database = Database(db_settings(UNREACHABLE))

    with caplog.at_level(logging.DEBUG), pytest.raises(DatabaseUnavailableError) as error:
        await database.check()

    everything = (
        caplog.text
        + str(error.value)
        + repr(error.value)
        + "".join(traceback.format_exception(error.value))
    )
    assert error.value.code == "database_unavailable" and error.value.http_status == 503
    assert error.value.message == "The database could not be reached"
    assert (
        PASSWORD not in everything and "127.0.0.1" not in everything and "probe_" not in everything
    )
    assert "database_unavailable database=postgresql+asyncpg error_type=" in caplog.text
    await database.dispose()


class DriverError(Exception):
    """What a driver raises at connection time: not an OSError, not a SQLAlchemy error."""


async def test_a_driver_error_at_connection_time_is_reported_without_its_message(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """``asyncpg`` says: password authentication failed for user "probe_user". Never shown."""
    database = Database(db_settings(POSTGRES))

    def refuse(self: AsyncEngine) -> None:
        raise DriverError('password authentication failed for user "probe_user" at db.internal')

    monkeypatch.setattr(AsyncEngine, "connect", refuse)

    with caplog.at_level(logging.DEBUG), pytest.raises(DatabaseUnavailableError) as error:
        await database.check()

    everything = caplog.text + str(error.value) + "".join(traceback.format_exception(error.value))
    assert "probe_user" not in everything and "db.internal" not in everything
    assert "database_unavailable database=postgresql+asyncpg error_type=DriverError" in caplog.text
    assert error.value.__cause__ is None
    await database.dispose()


async def test_a_database_that_works_passes_the_check(tmp_path: Path) -> None:
    database = Database(sqlite_file(tmp_path))

    await database.check()
    await database.dispose()


def test_a_database_folder_that_cannot_be_created_is_reported_without_its_path(
    tmp_path: Path,
) -> None:
    blocker = tmp_path / "file-not-a-folder"
    blocker.write_text("x", encoding="utf-8")

    with pytest.raises(DatabaseUnavailableError) as error:
        create_engine(db_settings(f"sqlite+aiosqlite:///{blocker / 'inner' / 'x.db'}"))

    assert error.value.message == "The database folder could not be created"
    assert str(tmp_path) not in str(error.value) and error.value.__cause__ is None


async def test_no_log_line_of_a_normal_session_holds_the_url(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    settings = sqlite_file(tmp_path)
    configure_logging("DEBUG")  # the application's own set-up: it keeps the drivers quiet
    with caplog.at_level(logging.DEBUG):
        database = await with_notes(Database(settings))
        async with database.session() as session:
            await session.execute(insert(NOTES).values(label="a secret label"))
        await database.check()
        await database.dispose()

    assert str(tmp_path) not in caplog.text and "a secret label" not in caplog.text


@pytest.mark.parametrize("name", ["aiosqlite", "sqlalchemy.engine", "sqlalchemy.pool"])
def test_the_applications_logging_keeps_the_database_libraries_at_warning(name: str) -> None:
    configure_logging("DEBUG")

    assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING


def test_the_base_names_every_constraint_so_that_migrations_can_change_it() -> None:
    assert set(Base.metadata.naming_convention) == {"ix", "uq", "ck", "fk", "pk"}
