"""Migration 004: the consent columns and the retention index, on a database that holds data."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command

from tests.test_db_migrations import config_for, sqlite_url

OLD_ROW_TIME = "2026-01-05 10:00:00"


def seed_old(path: Path) -> str:
    owner = uuid.uuid4().hex
    with sqlite3.connect(path) as connection:
        connection.execute("INSERT INTO users (id) VALUES (?)", (owner,))
        connection.execute(
            "INSERT INTO usage_logs (user_id, operation, input_tokens, created_at) "
            "VALUES (?, 'cv_parse', 7, ?)",
            (owner, OLD_ROW_TIME),
        )
    return owner


def columns(path: Path, table: str) -> set[str]:
    with sqlite3.connect(path) as connection:
        return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}


def indexes(path: Path) -> set[str]:
    with sqlite3.connect(path) as connection:
        return {row[1] for row in connection.execute("PRAGMA index_list(usage_logs)")}


def test_the_upgrade_adds_two_empty_columns_and_keeps_every_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "app.db"
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    command.upgrade(config, "003")
    owner = seed_old(database)
    assert not {"consent_policy_version", "consent_timestamp"} & columns(database, "users")

    command.upgrade(config, "004")

    assert {"consent_policy_version", "consent_timestamp"} <= columns(database, "users")
    with sqlite3.connect(database) as connection:
        row = connection.execute(
            "SELECT consent_policy_version, consent_timestamp FROM users WHERE id = ?", (owner,)
        ).fetchone()
        logs = connection.execute("SELECT operation, input_tokens FROM usage_logs").fetchall()
        connection.execute("PRAGMA foreign_keys=ON")
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert row == (None, None)  # an existing user has no consent on record: asked at next sign-in
    assert logs == [("cv_parse", 7)]


def test_the_database_refuses_a_version_without_its_time_and_the_other_way_round(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "app.db"
    command.upgrade(config_for(sqlite_url(tmp_path), tmp_path, monkeypatch), "head")

    with sqlite3.connect(database) as connection:
        for sql in (
            "INSERT INTO users (id, consent_policy_version) VALUES ('a', '2026-11')",
            "INSERT INTO users (id, consent_timestamp) VALUES ('b', '2026-11-01 10:00:00')",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="consent_comes_together"):
                connection.execute(sql)
        connection.execute(
            "INSERT INTO users (id, consent_policy_version, consent_timestamp) "
            "VALUES ('c', '2026-11', '2026-11-01 10:00:00')"
        )
        connection.execute("INSERT INTO users (id) VALUES ('d')")  # none at all is fine


def test_the_retention_index_exists_after_the_upgrade(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    command.upgrade(config, "003")
    assert "ix_usage_logs_created_at" not in indexes(tmp_path / "app.db")

    command.upgrade(config, "004")

    assert "ix_usage_logs_created_at" in indexes(tmp_path / "app.db")
    assert "ix_usage_logs_user_id_created_at" in indexes(tmp_path / "app.db")  # the old one stays


def test_the_models_and_the_migrations_agree_at_the_head(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    command.upgrade(config, "head")

    command.check(config)


def test_going_back_removes_the_columns_and_the_index_and_keeps_the_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "app.db"
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    command.upgrade(config, "head")
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO users (id, consent_policy_version, consent_timestamp) "
            "VALUES ('c', '2026-11', '2026-11-01 10:00:00')"
        )
        connection.execute(
            "INSERT INTO usage_logs (user_id, operation, input_tokens) VALUES ('c', 'cv_parse', 3)"
        )

    command.downgrade(config, "003")

    assert not {"consent_policy_version", "consent_timestamp"} & columns(database, "users")
    assert "ix_usage_logs_created_at" not in indexes(database)
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT id FROM users").fetchall() == [("c",)]
        assert connection.execute("SELECT input_tokens FROM usage_logs").fetchall() == [(3,)]
    command.upgrade(config, "head")  # and forward again
    command.check(config)


@pytest.mark.anyio
async def test_the_models_own_schema_refuses_a_lone_version_too() -> None:
    """Fresh databases (create_all) carry the same named CHECK as the migration."""
    from sqlalchemy.exc import IntegrityError

    from app.db.models import User
    from tests.db_helpers import fresh_database, make_user

    async with fresh_database() as db, db.session() as session:
        user = make_user()
        user.consent_policy_version = "2026-11"
        user.consent_timestamp = None
        session.add(user)
        with pytest.raises(IntegrityError, match=r"ck_users_consent_comes_together(?![_\w])"):
            await session.flush()
        await session.rollback()
    assert User.__table__.c.consent_policy_version is not None
