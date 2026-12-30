"""``PUT /api/v1/users/me/onboarding`` and migration 013 (G7): the introduction is seen once."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from alembic import command
from fastapi.testclient import TestClient

from app.main import create_app
from tests.test_auth_api import auth_settings, bearer, log_in, seed
from tests.test_db_migrations import config_for, sqlite_url, version_of

ME = "/api/v1/users/me"


def columns(database: Path, table: str) -> set[str]:
    with closing(sqlite3.connect(database)) as db:
        return {str(row[1]) for row in db.execute(f"PRAGMA table_info({table})")}


def test_the_first_date_is_kept_and_belongs_to_one_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")
    seed(settings, "mehmet")
    with TestClient(create_app(settings)) as client:
        assert client.put(f"{ME}/onboarding").status_code == 401
        ayse, mehmet = (bearer(log_in(client, name)) for name in ("ayse", "mehmet"))
        assert client.get(ME, headers=ayse).json()["onboarding_done_at"] is None

        first = client.put(f"{ME}/onboarding", headers=ayse)
        again = client.put(f"{ME}/onboarding", headers=ayse)

        assert first.status_code == 200 and set(first.json()) == {"done_at"}
        assert again.json() == first.json()
        assert client.get(ME, headers=ayse).json()["onboarding_done_at"] is not None
        assert client.get(ME, headers=mehmet).json()["onboarding_done_at"] is None


def test_migration_013_goes_up_and_down(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    database = tmp_path / "app.db"
    command.upgrade(config, "012")
    assert "onboarding_done_at" not in columns(database, "users")
    command.upgrade(config, "head")
    assert version_of(database) == ["013"] and "onboarding_done_at" in columns(database, "users")
    command.downgrade(config, "012")
    assert "onboarding_done_at" not in columns(database, "users")
