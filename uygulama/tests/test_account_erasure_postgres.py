"""The erasure on a real PostgreSQL: rows are really gone, and the schema's cascade is a backstop.

Skipped unless ``TEST_POSTGRES_URL`` points to an EMPTY database made for the tests (see
``tests/test_db_postgres.py``): every test undoes the migrations and applies them again.
"""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import text

from app.core.config import DatabaseSettings
from app.core.database import Database
from app.db.repositories import ApiKeyRepository, UsageLogRepository, UserRepository
from app.db.repositories.users import ErasureReport
from app.schemas.accounts import ApiKeyCreate, UsageLogCreate, UserCreate
from app.services.accounts import AccountService
from tests.db_helpers import key_hash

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


def database() -> Database:
    assert URL
    return Database(DatabaseSettings(_env_file=None, database_url=SecretStr(URL)))


async def make_account(db: Database, secret: str, logs: int) -> uuid.UUID:
    async with db.session() as session:
        user = await UserRepository(session).create(UserCreate())
        key = await ApiKeyRepository(session).create(
            ApiKeyCreate(user_id=user.id, key_prefix=secret[:8], key_hash=key_hash(secret))
        )
        for number in range(logs):
            await UsageLogRepository(session).create(
                UsageLogCreate(
                    user_id=user.id,
                    api_key_id=key.id if number == 0 else None,
                    operation="cv_parse",
                )
            )
        return user.id


async def counts(db: Database, user_id: uuid.UUID) -> tuple[int, int, int]:
    async with db.engine.connect() as connection:
        found = []
        for table, column in (("users", "id"), ("api_keys", "user_id"), ("usage_logs", "user_id")):
            query = text(f"SELECT COUNT(*) FROM {table} WHERE {column} = :id")  # noqa: S608
            found.append((await connection.execute(query, {"id": user_id})).scalar_one())
    return found[0], found[1], found[2]


async def test_an_erased_account_has_exactly_zero_rows_and_the_other_account_keeps_its_own(
    migrated_postgres: None,
) -> None:
    db = database()
    try:
        first = await make_account(db, "sk-first", 4)
        second = await make_account(db, "sk-second", 2)

        async with db.session() as session:
            await AccountService(UserRepository(session)).delete_account(first)

        assert await counts(db, first) == (0, 0, 0)
        assert await counts(db, second) == (1, 1, 2)
    finally:
        await db.dispose()


async def test_the_report_counts_what_was_removed(migrated_postgres: None) -> None:
    db = database()
    try:
        owner = await make_account(db, "sk-first", 3)
        async with db.session() as session:
            report = await UserRepository(session).erase(owner)

        assert report == ErasureReport(api_keys=1, usage_logs=3)
    finally:
        await db.dispose()


async def test_the_schema_cascades_on_its_own_as_a_second_line_of_defence(
    migrated_postgres: None,
) -> None:
    """A bare ``DELETE FROM users`` leaves no child row: the foreign keys cascade."""
    db = database()
    try:
        owner = await make_account(db, "sk-first", 3)
        async with db.engine.begin() as connection:
            await connection.execute(text("DELETE FROM users WHERE id = :id"), {"id": owner})

        assert await counts(db, owner) == (0, 0, 0)
    finally:
        await db.dispose()


async def test_a_failed_erasure_leaves_everything_in_place(migrated_postgres: None) -> None:
    db = database()
    try:
        owner = await make_account(db, "sk-first", 2)

        class Boom(Exception):
            pass

        with pytest.raises(Boom):
            async with db.session() as session:
                assert await UserRepository(session).erase(owner) is not None
                raise Boom  # the unit of work fails before its commit

        assert await counts(db, owner) == (1, 1, 2)
    finally:
        await db.dispose()
