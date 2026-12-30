"""Migration 002 on a database that already holds data, and the rules the database itself keeps."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command
from pydantic import SecretStr
from sqlalchemy import text

from app.core.config import DatabaseSettings
from app.core.database import create_engine
from app.core.exceptions import DatabaseIntegrityError
from app.db.repositories import UserRepository
from app.schemas.accounts import UserCreate
from tests.db_helpers import fresh_database
from tests.test_db_migrations import config_for, sqlite_url

pytestmark = pytest.mark.anyio

HASH = "$2b$12$" + "a" * 53
TABLES = ("users", "api_keys", "usage_logs")


def counts(path: Path) -> list[int]:
    with sqlite3.connect(path) as connection:
        return [connection.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES]


def fill(path: Path) -> str:
    """One account with a key and a usage row, as they are at revision 001."""
    owner = uuid.uuid4().hex
    with sqlite3.connect(path) as connection:
        connection.execute("INSERT INTO users (id, plan) VALUES (?, 'pro')", (owner,))
        connection.execute(
            "INSERT INTO api_keys (id, user_id, key_prefix, key_hash) VALUES (?, ?, 'sk-', ?)",
            (uuid.uuid4().hex, owner, "a" * 64),
        )
        connection.execute(
            "INSERT INTO usage_logs (user_id, operation, input_tokens) VALUES (?, 'cv_parse', 7)",
            (owner,),
        )
    return owner


def refused(path: Path, sql: str) -> bool:
    """Does the database refuse this statement (foreign keys on, as in the application)?"""
    with sqlite3.connect(path) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            connection.execute(sql)
        except sqlite3.IntegrityError:
            return True
        return False


# === the upgrade keeps what is there ================================================


def test_upgrading_a_database_with_data_keeps_every_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "app.db"
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    command.upgrade(config, "001")
    owner = fill(database)
    assert counts(database) == [1, 1, 1]

    command.upgrade(config, "head")

    assert counts(database) == [
        1,
        1,
        1,
    ]  # the rebuild of users did not delete the rows that belong to it
    with sqlite3.connect(database) as connection:
        assert connection.execute(
            "SELECT plan, username, password_hash FROM users WHERE id = ?", (owner,)
        ).fetchone() == ("pro", None, None)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_the_downgrade_also_keeps_every_row_and_takes_the_columns_away(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "app.db"
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    command.upgrade(config, "001")
    fill(database)
    command.upgrade(config, "head")

    command.downgrade(config, "001")

    assert counts(database) == [1, 1, 1]
    with sqlite3.connect(database) as connection:
        columns = [row[1] for row in connection.execute("PRAGMA table_info(users)")]
    assert not {"username", "password_hash", "password_changed_at"} & set(columns)


def test_the_migrated_database_has_no_drift_from_the_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    command.upgrade(config, "head")

    command.check(config)  # raises if the models and the migrations disagree


# === the rules are in the migrated database, not only in the code ===================


@pytest.fixture
def migrated_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    command.upgrade(config_for(sqlite_url(tmp_path), tmp_path, monkeypatch), "head")
    fill(tmp_path / "app.db")
    return tmp_path / "app.db"


@pytest.mark.parametrize(
    "values",
    [
        "'ab', '{hash}'",  # too short for a handle
        "'a@b.com', '{hash}'",  # an e-mail address
        "'ayse@x', '{hash}'",
        "'ayse', 'plain-text-password'",  # not a hash
        "'ayse', '$2b$12$short'",  # not long enough to be one
        "'ayse', NULL",  # a user name without a password
        "NULL, '{hash}'",  # a password without a user name
    ],
)
def test_the_migrated_database_refuses_what_is_not_a_handle_and_a_hash(
    migrated_file: Path, values: str
) -> None:
    row = values.format(hash=HASH)
    sql = f"INSERT INTO users (id, username, password_hash) VALUES ('{uuid.uuid4().hex}', {row})"

    assert refused(migrated_file, sql)


def test_the_migrated_database_accepts_a_handle_and_a_hash_and_an_account_with_neither(
    migrated_file: Path,
) -> None:
    good = (
        "INSERT INTO users (id, username, password_hash) "
        f"VALUES ('{uuid.uuid4().hex}', 'ayse', '{HASH}')"
    )
    neither = f"INSERT INTO users (id) VALUES ('{uuid.uuid4().hex}')"

    assert not refused(migrated_file, good) and not refused(migrated_file, neither)


def test_two_accounts_cannot_share_a_user_name_but_many_may_have_none(migrated_file: Path) -> None:
    with sqlite3.connect(migrated_file) as connection:
        connection.execute(
            f"INSERT INTO users (id, username, password_hash) VALUES ('1', 'ayse', '{HASH}')"
        )
        for number in ("2", "3", "4"):  # no user name: not a duplicate of each other
            connection.execute("INSERT INTO users (id) VALUES (?)", (number,))

    assert refused(
        migrated_file,
        f"INSERT INTO users (id, username, password_hash) VALUES ('5', 'ayse', '{HASH}')",
    )


def test_the_rules_of_the_first_migration_survived_the_rebuild(migrated_file: Path) -> None:
    assert refused(
        migrated_file,
        f"INSERT INTO users (id, monthly_token_quota) VALUES ('{uuid.uuid4().hex}', -1)",
    )
    assert refused(
        migrated_file,
        "INSERT INTO api_keys (id, user_id, key_prefix, key_hash) VALUES ('x', 'nobody', 'sk-', '"
        + "b" * 64
        + "')",
    )
    assert refused(
        migrated_file, "INSERT INTO usage_logs (user_id, operation) VALUES ('nobody', 'cv_parse')"
    )
    assert refused(
        migrated_file,
        "INSERT INTO usage_logs (user_id, operation) "
        "VALUES ((SELECT id FROM users LIMIT 1), 'not_an_operation')",
    )


def test_deleting_an_account_still_deletes_what_belongs_to_it_after_the_rebuild(
    migrated_file: Path,
) -> None:
    with sqlite3.connect(migrated_file) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("DELETE FROM users")
        assert [connection.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES] == [
            0,
            0,
            0,
        ]


# === the same rules, reached through a repository ===================================


async def test_a_repository_gets_a_conflict_for_an_email_a_plain_text_and_a_lonely_user_name() -> (
    None
):
    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)
        for bad in (
            UserCreate.model_construct(username="a@b.com", password_hash=HASH),
            UserCreate.model_construct(username="ayse", password_hash="plain-text-password"),
            UserCreate.model_construct(username="ayse", password_hash=None),
            UserCreate.model_construct(username=None, password_hash=HASH),
            UserCreate.model_construct(username="ab", password_hash=HASH),
        ):
            with pytest.raises(DatabaseIntegrityError):
                await users.create(bad)
        assert await users.count() == 0


async def test_a_duplicate_user_name_is_a_conflict_and_a_missing_one_is_never_a_duplicate() -> None:
    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)
        await users.create(UserCreate())
        await users.create(UserCreate())  # two accounts that only use API keys
        await users.create(UserCreate(username="ayse", password_hash=HASH))

        with pytest.raises(DatabaseIntegrityError):
            await users.create(UserCreate(username="ayse", password_hash=HASH))


async def test_an_account_is_found_by_its_user_name() -> None:
    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)
        created = await users.create(UserCreate(username="ayse", password_hash=HASH))

        assert (await users.get_by_username("ayse")) is created
        assert (
            await users.get_by_username("AYSE") is None
        )  # the caller makes it lowercase: no guessing here
        assert await users.get_by_username("nobody") is None


# === the engine of a migration does not enforce foreign keys; the application's does ===


async def pragma_foreign_keys(for_migrations: bool, tmp_path: Path) -> int:
    settings = DatabaseSettings(
        _env_file=None, database_url=SecretStr(sqlite_url(tmp_path, "pragma.db"))
    )
    engine = create_engine(settings, for_migrations=for_migrations)
    try:
        async with engine.connect() as connection:
            return int((await connection.execute(text("PRAGMA foreign_keys"))).scalar_one())
    finally:
        await engine.dispose()


async def test_a_migration_engine_leaves_foreign_keys_off_and_the_application_turns_them_on(
    tmp_path: Path,
) -> None:
    assert await pragma_foreign_keys(for_migrations=True, tmp_path=tmp_path) == 0
    assert await pragma_foreign_keys(for_migrations=False, tmp_path=tmp_path) == 1
