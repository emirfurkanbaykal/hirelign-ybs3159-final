"""Consent and retention on a real PostgreSQL: migration 004, timestamptz, batches, the index.

Skipped unless ``TEST_POSTGRES_URL`` points to an EMPTY database made for the tests (see
``tests/test_db_postgres.py``): every test undoes the migrations and applies them again.
"""

import os
from datetime import timedelta
from pathlib import Path

import anyio
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.config import DatabaseSettings
from app.core.database import Database
from app.db.repositories import UsageLogRepository, UserRepository
from app.schemas.accounts import UserCreate, UserUpdate
from app.services.retention import RetentionService
from tests.db_helpers import at

URL = os.environ.get("TEST_POSTGRES_URL")
pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not URL, reason="set TEST_POSTGRES_URL to run the PostgreSQL tests"),
]
ROOT = Path(__file__).resolve().parent.parent
NOW = at(2026, 11, 21, 12)


def config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Config:
    assert URL
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.chdir(tmp_path)
    result = Config(str(ROOT / "alembic.ini"))
    result.set_main_option("script_location", str(ROOT / "migrations"))
    result.attributes["configure_logger"] = False
    return result


@pytest.fixture
def migrated_postgres(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Config:
    cfg = config(monkeypatch, tmp_path)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    return cfg


def database() -> Database:
    assert URL
    return Database(DatabaseSettings(_env_file=None, database_url=SecretStr(URL)))


async def insert_logs(db: Database, ages: list[int]) -> None:
    async with db.engine.begin() as connection:
        owner = (
            await connection.execute(
                text("INSERT INTO users (id) VALUES (gen_random_uuid()) RETURNING id")
            )
        ).scalar_one()
        for age in ages:
            await connection.execute(
                text(
                    "INSERT INTO usage_logs (user_id, operation, input_tokens, created_at) "
                    "VALUES (:u, 'cv_parse', :n, :t)"
                ),
                {"u": owner, "n": age, "t": NOW - timedelta(days=age)},
            )


async def tokens_left(db: Database) -> list[int]:
    async with db.engine.connect() as connection:
        rows = await connection.execute(text("SELECT input_tokens FROM usage_logs ORDER BY 1"))
        return [int(r[0]) for r in rows]


async def test_the_migration_adds_the_columns_the_constraint_and_the_index(
    migrated_postgres: Config,
) -> None:
    db = database()
    try:
        async with db.engine.connect() as connection:
            columns = {
                r[0]: r[1]
                for r in await connection.execute(
                    text(
                        "SELECT column_name, data_type FROM information_schema.columns "
                        "WHERE table_name = 'users' AND column_name LIKE 'consent%'"
                    )
                )
            }
            index = (
                await connection.execute(
                    text("SELECT 1 FROM pg_indexes WHERE indexname = 'ix_usage_logs_created_at'")
                )
            ).scalar()
        assert columns == {
            "consent_policy_version": "character varying",
            "consent_timestamp": "timestamp with time zone",
        }
        assert index == 1
        await anyio.to_thread.run_sync(command.check, migrated_postgres)  # models = migrations
    finally:
        await db.dispose()


async def test_the_database_refuses_a_version_without_its_time(migrated_postgres: Config) -> None:
    db = database()
    try:
        with pytest.raises(IntegrityError, match="consent_comes_together"):
            async with db.engine.begin() as connection:
                await connection.execute(
                    text(
                        "INSERT INTO users (id, consent_policy_version) "
                        "VALUES (gen_random_uuid(), 'v1')"
                    )
                )
    finally:
        await db.dispose()


async def test_the_consent_is_stored_in_utc_and_read_back_with_its_zone(
    migrated_postgres: Config,
) -> None:
    db = database()
    try:
        async with db.session() as session:
            users = UserRepository(session)
            user = await users.create(UserCreate())
            await users.update(
                user.id, UserUpdate(consent_policy_version="2026-11", consent_timestamp=NOW)
            )
        async with db.session() as session:
            read = await UserRepository(session).get(user.id)

        assert read is not None and read.consent_timestamp == NOW
        assert read.consent_policy_version == "2026-11"
    finally:
        await db.dispose()


async def test_the_purge_deletes_what_is_older_than_the_period_in_batches(
    migrated_postgres: Config,
) -> None:
    db = database()
    try:
        await insert_logs(db, [400, 300, 200, 150, 100, 91, 89, 30, 1])
        async with db.session() as session:
            report = await RetentionService(
                UsageLogRepository(session), retention_days=90, batch_size=4, clock=lambda: NOW
            ).purge()

        assert (report.deleted, report.batches) == (6, 2)  # 4 + 2
        assert await tokens_left(db) == [1, 30, 89]
    finally:
        await db.dispose()


async def test_a_log_exactly_at_the_cutoff_stays_and_an_empty_run_is_fine(
    migrated_postgres: Config,
) -> None:
    db = database()
    try:
        await insert_logs(db, [90])
        async with db.session() as session:
            job = RetentionService(
                UsageLogRepository(session), retention_days=90, clock=lambda: NOW
            )
            first, second = await job.purge(), await job.purge()

        assert (first.deleted, second.deleted) == (0, 0)
        assert await tokens_left(db) == [90]
    finally:
        await db.dispose()


async def test_the_age_filter_is_answered_by_the_index_not_by_reading_every_row(
    migrated_postgres: Config,
) -> None:
    db = database()
    try:
        await insert_logs(db, [200] * 3 + list(range(1, 60)))
        async with db.engine.begin() as connection:
            await connection.execute(text("ANALYZE usage_logs"))
            await connection.execute(text("SET LOCAL enable_seqscan = off"))
            plan = "\n".join(
                r[0]
                for r in await connection.execute(
                    text(
                        "EXPLAIN SELECT id FROM usage_logs "
                        "WHERE created_at < now() - interval '90 days'"
                    )
                )
            )

        assert "ix_usage_logs_created_at" in plan
    finally:
        await db.dispose()


async def test_going_back_and_forward_again_keeps_the_data(
    migrated_postgres: Config, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    db = database()
    try:
        await insert_logs(db, [5, 6])
    finally:
        await db.dispose()

    await anyio.to_thread.run_sync(command.downgrade, migrated_postgres, "003")
    await anyio.to_thread.run_sync(command.upgrade, migrated_postgres, "head")

    db = database()
    try:
        assert await tokens_left(db) == [5, 6]
    finally:
        await db.dispose()
