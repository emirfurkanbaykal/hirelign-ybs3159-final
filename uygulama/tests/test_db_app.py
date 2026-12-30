"""The database in the application: connected at startup, closed at shutdown, ready or not."""

import logging
import sqlite3
from pathlib import Path
from typing import Annotated

import pytest
from alembic import command
from alembic.config import Config
from fastapi import Depends
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.core.config import Settings
from app.core.database import Database, DatabaseUnavailableError
from app.db.models import User
from app.main import create_app

ROOT = Path(__file__).resolve().parent.parent
PASSWORD = "hunter2-SECRET-password"
UNREACHABLE = f"postgresql+asyncpg://probe_user:{PASSWORD}@127.0.0.1:1/probe_db"


def settings_for(url: str) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        cors_allowed_origins="http://localhost:8501",
        database_url=SecretStr(url),
    )


def migrated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Settings that point to a SQLite file with every migration applied."""
    url = f"sqlite+aiosqlite:///{tmp_path / 'app.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(tmp_path)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")
    return settings_for(url)


# === startup and shutdown ====================================================================


def test_the_application_connects_to_the_database_at_startup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    application = create_app(migrated(tmp_path, monkeypatch))

    with TestClient(application):
        database = application.state.database

        assert isinstance(database, Database) and database.engine.dialect.is_async


def test_the_connections_are_closed_at_shutdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    disposed: list[Database] = []
    original = Database.dispose

    async def counting(self: Database) -> None:
        disposed.append(self)
        await original(self)

    monkeypatch.setattr(Database, "dispose", counting)
    application = create_app(migrated(tmp_path, monkeypatch))

    with caplog.at_level(logging.INFO), TestClient(application):
        assert disposed == []
    assert len(disposed) == 1 and disposed[0] is application.state.database
    assert "database_closed database=sqlite+aiosqlite" in caplog.text


def test_startup_says_which_kind_of_database_and_nothing_more(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    application = create_app(migrated(tmp_path, monkeypatch))

    with caplog.at_level(logging.DEBUG), TestClient(application):
        pass

    assert "database_connected database=sqlite+aiosqlite schema=current" in caplog.text
    assert str(tmp_path) not in caplog.text and "app.db" not in caplog.text


def test_a_database_without_the_migrations_starts_with_a_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    application = create_app(settings_for(f"sqlite+aiosqlite:///{tmp_path / 'empty.db'}"))

    with caplog.at_level(logging.INFO), TestClient(application):
        pass

    assert "schema=unmigrated" in caplog.text and "alembic upgrade head" in caplog.text


def test_the_application_does_not_start_without_its_database(
    caplog: pytest.LogCaptureFixture,
) -> None:
    application = create_app(settings_for(UNREACHABLE))

    with (
        caplog.at_level(logging.DEBUG),
        pytest.raises(DatabaseUnavailableError),
        TestClient(application),
    ):
        pass

    assert "database_unavailable database=postgresql+asyncpg" in caplog.text
    assert (
        PASSWORD not in caplog.text
        and "127.0.0.1" not in caplog.text
        and "probe_" not in caplog.text
    )


def test_a_failed_startup_still_closes_what_it_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    disposed: list[bool] = []
    original = Database.dispose

    async def counting(self: Database) -> None:
        disposed.append(True)
        await original(self)

    monkeypatch.setattr(Database, "dispose", counting)

    with pytest.raises(DatabaseUnavailableError), TestClient(create_app(settings_for(UNREACHABLE))):
        pass

    assert disposed == [True]


# === liveness and readiness ================================================================


def test_liveness_does_not_need_the_database() -> None:
    client = TestClient(create_app(settings_for(UNREACHABLE)))  # no lifespan: no database

    assert client.get("/health").status_code == 200


def test_readiness_is_unavailable_when_the_application_has_no_database() -> None:
    response = TestClient(create_app(settings_for(UNREACHABLE))).get("/health/ready")

    assert response.status_code == 503 and response.json()["code"] == "database_unavailable"


def test_readiness_is_ready_when_the_database_answers_and_the_migrations_are_applied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(create_app(migrated(tmp_path, monkeypatch))) as client:
        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok", "schema_version": "current"}


def test_readiness_is_unavailable_until_the_migrations_are_applied(tmp_path: Path) -> None:
    with TestClient(
        create_app(settings_for(f"sqlite+aiosqlite:///{tmp_path / 'empty.db'}"))
    ) as client:
        response = client.get("/health/ready")

    assert response.status_code == 503 and response.json()["code"] == "database_schema_outdated"
    assert "alembic upgrade head" in response.json()["error"]


def test_readiness_notices_a_database_that_is_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = migrated(tmp_path, monkeypatch)
    with sqlite3.connect(tmp_path / "app.db") as connection:
        connection.execute("UPDATE alembic_version SET version_num = '000'")

    with TestClient(create_app(settings)) as client:
        response = client.get("/health/ready")

    assert response.status_code == 503 and response.json()["code"] == "database_schema_outdated"


def test_readiness_reveals_nothing_about_the_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(create_app(migrated(tmp_path, monkeypatch))) as client:
        ok = client.get("/health/ready").text
    with TestClient(
        create_app(settings_for(f"sqlite+aiosqlite:///{tmp_path / 'other.db'}"))
    ) as client:
        not_ready = client.get("/health/ready").text

    for body in (ok, not_ready):
        assert (
            str(tmp_path) not in body
            and "sqlite" not in body
            and "aiosqlite" not in body
            and ".db" not in body
        )


# === a session per request ===================================================================


def application_with_routes(settings: Settings) -> TestClient:
    application = create_app(settings)

    @application.post("/probe/users")
    async def add_user(
        session: Annotated[AsyncSession, Depends(get_session)], fail: bool = False
    ) -> dict[str, int]:
        session.add(User())
        await session.flush()
        if fail:
            raise RuntimeError("the request failed after the insert")
        return {"ok": 1}

    @application.get("/probe/users")
    async def count_users(session: Annotated[AsyncSession, Depends(get_session)]) -> dict[str, int]:
        return {
            "users": int(
                (await session.execute(select(func.count()).select_from(User))).scalar_one()
            )
        }

    return TestClient(application, raise_server_exceptions=False)


def test_a_request_session_is_committed_when_the_request_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with application_with_routes(migrated(tmp_path, monkeypatch)) as client:
        assert client.post("/probe/users").status_code == 200
        assert client.post("/probe/users").status_code == 200

        assert client.get("/probe/users").json() == {"users": 2}


def test_a_request_session_is_rolled_back_when_the_request_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with application_with_routes(migrated(tmp_path, monkeypatch)) as client:
        assert client.post("/probe/users").status_code == 200
        assert client.post("/probe/users", params={"fail": "true"}).status_code == 500

        assert client.get("/probe/users").json() == {"users": 1}


def test_a_route_that_needs_the_database_gets_a_clear_error_when_there_is_none() -> None:
    client = application_with_routes(settings_for(UNREACHABLE))  # no lifespan

    response = client.get("/probe/users")

    assert response.status_code == 503 and response.json()["code"] == "database_unavailable"
