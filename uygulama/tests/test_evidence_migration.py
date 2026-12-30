"""F1 (kırmızı iskelet): migration 009 adds the evidence kind and the marketing columns (SQLite)."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command

from tests.test_db_migrations import config_for, sqlite_url

USER_ID = uuid.uuid4().hex
ITEM_ID = uuid.uuid4().hex


def columns(path: Path, table: str) -> set[str]:
    with sqlite3.connect(path) as connection:
        return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}  # noqa: S608


def kinds(path: Path) -> list[str]:
    with sqlite3.connect(path) as connection:
        return [row[0] for row in connection.execute("SELECT kind FROM vault_items")]


def test_upgrade_downgrade_upgrade_009_on_sqlite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    database = tmp_path / "app.db"
    command.upgrade(config, "008")
    assert "marketing_opt_in" not in columns(database, "users")

    command.upgrade(config, "009")  # the migration of F1: it must exist and run on SQLite

    assert {"marketing_opt_in", "marketing_changed_at"} <= columns(database, "users")
    with sqlite3.connect(database) as connection:
        connection.execute("INSERT INTO users (id) VALUES (?)", (USER_ID,))
        connection.execute(
            "INSERT INTO vault_items (id, user_id, kind, sealed) VALUES (?, ?, 'evidence', ?)",
            (ITEM_ID, USER_ID, b"sealed-bytes"),
        )
        connection.execute(
            "INSERT INTO vault_items (id, user_id, kind, sealed) VALUES (?, ?, 'contact', ?)",
            (uuid.uuid4().hex, USER_ID, b"other-bytes"),
        )
        stored = connection.execute("SELECT marketing_opt_in FROM users").fetchone()[0]
    assert stored in (0, False)  # a new account has no marketing consent
    assert sorted(kinds(database)) == ["contact", "evidence"]

    command.downgrade(config, "008")

    assert kinds(database) == ["contact"]  # the evidence rows are gone, the others stay
    assert not {"marketing_opt_in", "marketing_changed_at"} & columns(database, "users")

    command.upgrade(config, "009")

    assert {"marketing_opt_in", "marketing_changed_at"} <= columns(database, "users")
    assert kinds(database) == ["contact"]


def test_audit_accepts_009_and_kind_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.database import Base
    from app.db import models  # noqa: F401  (the tables register themselves on Base)
    from app.db.audit import assert_zero_data_retention

    assert_zero_data_retention(Base.metadata)  # the two new columns break no privacy rule

    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    database = tmp_path / "app.db"
    command.upgrade(config, "head")
    with sqlite3.connect(database) as connection:
        connection.execute("INSERT INTO users (id) VALUES (?)", (USER_ID,))
        connection.execute(
            "INSERT INTO vault_items (id, user_id, kind, sealed) VALUES (?, ?, 'evidence', ?)",
            (ITEM_ID, USER_ID, b"sealed-bytes"),
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO vault_items (id, user_id, kind, sealed) VALUES (?, ?, 'bogus', ?)",
                (uuid.uuid4().hex, USER_ID, b"other-bytes"),
            )
        opt_in, changed = connection.execute(
            "SELECT marketing_opt_in, marketing_changed_at FROM users"
        ).fetchone()
    assert opt_in in (0, False) and changed is None
