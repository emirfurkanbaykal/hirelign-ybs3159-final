"""Authentication on a real PostgreSQL: the migration with data, the rules, a race, a lost login.

Skipped unless ``TEST_POSTGRES_URL`` points to an EMPTY database made for the tests.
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
from app.core.exceptions import (
    InvalidCredentialsError,
    NotAuthenticatedError,
    UsernameTakenError,
)
from app.db.repositories import UserRepository
from app.schemas.accounts import UserCreate
from tests.auth_helpers import PASSWORD, Clock, CountingHasher, build_service, signup
from tests.test_credentials_migration import HASH

URL = os.environ.get("TEST_POSTGRES_URL")
pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not URL, reason="set TEST_POSTGRES_URL to run the PostgreSQL tests"),
]
ROOT = Path(__file__).resolve().parent.parent


def alembic_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Config:
    assert URL
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.chdir(tmp_path)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.attributes["configure_logger"] = False
    return config


@pytest.fixture
def migrated_postgres(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    config = alembic_config(monkeypatch, tmp_path)
    command.downgrade(config, "base")
    command.upgrade(config, "head")


def database(url: str | None = None) -> Database:
    chosen = url or URL
    assert chosen
    return Database(DatabaseSettings(_env_file=None, database_url=SecretStr(chosen)))


async def migrate(action: object, config: Config, revision: str) -> None:
    """Alembic opens an event loop of its own: it cannot run inside the loop of a test."""
    await anyio.to_thread.run_sync(action, config, revision)  # type: ignore[arg-type]


async def scalar(db: Database, sql: str) -> object:
    async with db.engine.connect() as connection:
        return (await connection.execute(text(sql))).scalar_one()


# === the migration, with data in it =================================================


async def test_the_credentials_migration_keeps_the_rows_and_can_be_undone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    config = alembic_config(monkeypatch, tmp_path)
    await migrate(command.downgrade, config, "base")
    await migrate(command.upgrade, config, "001")
    db = database()
    owner = uuid.uuid4()
    async with db.engine.begin() as connection:
        await connection.execute(
            text("INSERT INTO users (id, plan) VALUES (:id, 'pro')"), {"id": owner}
        )
        await connection.execute(
            text(
                "INSERT INTO api_keys (id, user_id, key_prefix, key_hash) "
                "VALUES (:k, :u, 'sk-', :h)"
            ),
            {"k": uuid.uuid4(), "u": owner, "h": "a" * 64},
        )
        await connection.execute(
            text("INSERT INTO usage_logs (user_id, operation) VALUES (:u, 'cv_parse')"),
            {"u": owner},
        )

    await migrate(command.upgrade, config, "head")
    after_up = [
        await scalar(db, f"SELECT count(*) FROM {t}") for t in ("users", "api_keys", "usage_logs")
    ]
    await migrate(command.downgrade, config, "001")
    after_down = [
        await scalar(db, f"SELECT count(*) FROM {t}") for t in ("users", "api_keys", "usage_logs")
    ]
    await migrate(command.upgrade, config, "head")
    await db.dispose()

    assert after_up == [1, 1, 1] and after_down == [1, 1, 1]


# === the rules of the database ======================================================


async def test_postgresql_refuses_an_email_a_plain_text_and_a_lonely_user_name(
    migrated_postgres: None,
) -> None:
    db = database()
    bad = [
        ("a@b.com", HASH),
        ("ab", HASH),
        ("ayse", "plain-text-password"),
        ("ayse", None),
        (None, HASH),
    ]
    async with db.session() as session:
        users = UserRepository(session)
        for username, password_hash in bad:
            with pytest.raises(Exception, match="database_conflict|conflicts"):
                await users.create(
                    UserCreate.model_construct(username=username, password_hash=password_hash)
                )
        assert await users.count() == 0
    await db.dispose()


# === the whole flow =================================================================


async def test_an_account_logs_in_changes_its_password_and_its_old_tokens_die(
    migrated_postgres: None,
) -> None:
    db = database()
    clock = Clock()
    async with db.session() as session:
        service, users = build_service(session, clock)
        account = await service.register(signup())
        old = (await service.login("ayse", PASSWORD)).access_token
        assert (await service.resolve_token(old)).id == account.id

        clock.advance(minutes=1)
        from tests.test_auth_service import change

        fresh = await service.change_password(account.id, change())
        clock.advance(seconds=1)

        with pytest.raises(NotAuthenticatedError):
            await service.resolve_token(old)
        assert (await service.resolve_token(fresh.access_token)).id == account.id
        with pytest.raises(InvalidCredentialsError):
            await service.login("ayse", PASSWORD)
        stored = await users.get(account.id)
        assert stored is not None and stored.password_changed_at is not None
        assert stored.password_changed_at.tzinfo is not None  # timestamptz comes back with its zone
    await db.dispose()


async def test_two_registrations_of_the_same_name_at_the_same_moment_have_one_winner(
    migrated_postgres: None,
) -> None:
    db = database()
    outcomes: list[str] = []

    async def attempt() -> None:
        async with db.session() as session:
            service, _ = build_service(session, hasher=CountingHasher())
            try:
                await service.register(signup("race"))
                outcomes.append("won")
            except UsernameTakenError:
                outcomes.append("taken")

    async with anyio.create_task_group() as group:
        for _ in range(4):
            group.start_soon(attempt)

    assert sorted(outcomes) == ["taken", "taken", "taken", "won"]
    async with db.session() as session:
        assert await UserRepository(session).count() == 1
    await db.dispose()


async def test_a_login_when_the_database_login_is_refused_is_unavailable_and_leaks_nothing(
    migrated_postgres: None, caplog: pytest.LogCaptureFixture
) -> None:
    assert URL
    head, _, rest = URL.partition("://")
    credentials, _, location = rest.rpartition("@")
    user = credentials.partition(":")[0]
    wrong = database(f"{head}://{user}:wrong-PASSWORD-probe@{location}")

    async with wrong.session() as session:
        service, _ = build_service(session)
        with caplog.at_level(logging.DEBUG), pytest.raises(DatabaseUnavailableError) as error:
            await service.login("ayse", PASSWORD)

    everything = caplog.text + str(error.value) + repr(error.value)
    assert "wrong-PASSWORD-probe" not in everything and PASSWORD not in everything
    await wrong.dispose()
