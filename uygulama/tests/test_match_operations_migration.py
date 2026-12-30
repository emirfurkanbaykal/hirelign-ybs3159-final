"""Migration 003: the two match operations, on a database that already holds data."""

import asyncio
import os
import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command
from httpx2 import ASGITransport, AsyncClient
from pydantic import SecretStr

from app.api.dependencies import get_embedding_provider, get_llm_provider
from app.core.database import Database
from app.core.usage import USAGE_OPERATIONS
from app.db.migrations import head_revision
from app.db.repositories import UsageLogRepository
from app.main import create_app
from tests.auth_helpers import KEY
from tests.embedding_fakes import ToyMultilingualEmbedder
from tests.match_helpers import ANALYZE, OPTIMIZE, RoutedLLM, analyze_body, cv_json, model_answers
from tests.test_auth_api import seed, token_for
from tests.test_auth_postgres import alembic_config
from tests.test_db_app import settings_for
from tests.test_db_migrations import ROOT, config_for, sqlite_url

NEW = ("match_analyze", "match_optimize")


def fill(path: Path) -> str:
    owner = uuid.uuid4().hex
    with sqlite3.connect(path) as connection:
        connection.execute("INSERT INTO users (id) VALUES (?)", (owner,))
        connection.execute(
            "INSERT INTO usage_logs (user_id, operation, input_tokens) VALUES (?, 'cv_parse', 7)",
            (owner,),
        )
    return owner


def accepts(path: Path, operation: str) -> bool:
    with sqlite3.connect(path) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        owner = connection.execute("SELECT id FROM users").fetchone()[0]
        try:
            connection.execute(
                "INSERT INTO usage_logs (user_id, operation) VALUES (?, ?)", (owner, operation)
            )
        except sqlite3.IntegrityError:
            return False
        connection.rollback()
        return True


def rows(path: Path) -> list[tuple[str, int]]:
    with sqlite3.connect(path) as connection:
        return connection.execute(
            "SELECT operation, input_tokens FROM usage_logs ORDER BY id"
        ).fetchall()


# === SQLite: the rule changes, the rows stay ========================================


def test_the_two_names_are_accepted_after_the_upgrade_and_not_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "app.db"
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    command.upgrade(config, "002")
    fill(database)
    assert [accepts(database, name) for name in NEW] == [False, False]

    command.upgrade(config, "003")

    assert [accepts(database, name) for name in NEW] == [True, True]
    assert accepts(database, "cv_parse") and not accepts(database, "made_up")


def test_upgrading_keeps_every_row_and_every_other_rule(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "app.db"
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    command.upgrade(config, "002")
    fill(database)

    command.upgrade(config, "003")

    assert rows(database) == [("cv_parse", 7)]
    with sqlite3.connect(database) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        for sql in (
            "INSERT INTO usage_logs (user_id, operation, duration_ms) "
            "VALUES ((SELECT id FROM users), 'cv_parse', -1)",
            "INSERT INTO usage_logs (user_id, operation) VALUES ('nobody', 'cv_parse')",
        ):
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute(sql)
    command.upgrade(config, "head")
    command.check(config)  # the models and the migrations agree (at the head)


def test_going_back_keeps_the_rows_under_the_nearest_old_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "app.db"
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    command.upgrade(config, "003")
    owner = fill(database)
    with sqlite3.connect(database) as connection:
        connection.executemany(
            "INSERT INTO usage_logs (user_id, operation, input_tokens) VALUES (?, ?, ?)",
            [(owner, "match_analyze", 900), (owner, "match_optimize", 3200)],
        )

    command.downgrade(config, "002")

    assert rows(database) == [("cv_parse", 7), ("job_parse", 900), ("optimization", 3200)]
    assert [accepts(database, name) for name in NEW] == [False, False]  # the old rule is back


def test_the_application_can_read_the_head_without_a_migration_running() -> None:
    """The migration files are loaded at start-up, outside Alembic: no ``op`` exists then."""
    assert head_revision(ROOT / "migrations") == "013"


def test_the_names_the_migration_adds_come_after_the_first_seven() -> None:
    assert USAGE_OPERATIONS[7:9] == NEW  # migration 008 adds the interview names after them


# === PostgreSQL: the same, and the whole flow writes its usage ======================

POSTGRES = os.environ.get("TEST_POSTGRES_URL")
needs_postgres = pytest.mark.skipif(not POSTGRES, reason="set TEST_POSTGRES_URL for PostgreSQL")


async def counts(operation_list: str) -> list[tuple[str, int]]:
    assert POSTGRES
    database = Database(settings_for(POSTGRES))
    try:
        async with database.engine.connect() as connection:
            from sqlalchemy import text

            result = await connection.execute(
                text(
                    "SELECT operation, input_tokens FROM usage_logs "
                    f"WHERE operation IN ({operation_list}) ORDER BY id"
                )
            )
            return [(row[0], row[1]) for row in result]
    finally:
        await database.dispose()


@needs_postgres
def test_postgresql_learns_the_two_names_and_goes_back_without_losing_rows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from sqlalchemy import text

    config = alembic_config(monkeypatch, tmp_path)
    command.downgrade(config, "base")
    command.upgrade(config, "002")

    async def insert(names: tuple[str, ...]) -> list[str]:
        assert POSTGRES
        database = Database(settings_for(POSTGRES))
        refused: list[str] = []
        try:
            async with database.engine.begin() as connection:
                owner = uuid.uuid4()
                await connection.execute(text("INSERT INTO users (id) VALUES (:id)"), {"id": owner})
            for name in names:
                try:
                    async with database.engine.begin() as connection:
                        await connection.execute(
                            text(
                                "INSERT INTO usage_logs (user_id, operation, input_tokens) "
                                "SELECT id, :op, 5 FROM users LIMIT 1"
                            ),
                            {"op": name},
                        )
                except Exception:
                    refused.append(name)
        finally:
            await database.dispose()
        return refused

    assert asyncio.run(insert(NEW)) == list(NEW)  # not known yet
    command.upgrade(config, "003")
    assert asyncio.run(insert((*NEW, "made_up"))) == ["made_up"]
    assert asyncio.run(counts("'match_analyze', 'match_optimize'")) == [
        ("match_analyze", 5),
        ("match_optimize", 5),
    ]
    command.upgrade(config, "head")
    command.check(config)
    command.downgrade(config, "003")

    command.downgrade(config, "002")

    assert asyncio.run(counts("'job_parse', 'optimization'")) == [
        ("job_parse", 5),
        ("optimization", 5),
    ]
    command.upgrade(config, "head")


@needs_postgres
def test_on_postgresql_both_endpoints_write_their_usage_to_the_database(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The DoD: the token usage is written by the repository, on a real database."""
    assert POSTGRES
    config = alembic_config(monkeypatch, tmp_path)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    settings = settings_for(POSTGRES).model_copy(
        update={"auth_secret_key": SecretStr(KEY), "auth_bcrypt_rounds": 4}
    )
    user_id = seed(settings, "ayse")
    llm, embeddings = RoutedLLM(model_answers()), ToyMultilingualEmbedder()
    app = create_app(settings)
    app.dependency_overrides[get_llm_provider] = lambda: llm
    app.dependency_overrides[get_embedding_provider] = lambda: embeddings
    headers = {"Authorization": f"Bearer {token_for(user_id)}"}

    async def run() -> list[tuple[str, int, int, bool]]:
        async with app.router.lifespan_context(app):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                analysis = await client.post(ANALYZE, json=analyze_body(), headers=headers)
                await client.post(
                    OPTIMIZE,
                    json={
                        "cv": cv_json(),
                        "job": analysis.json()["job"],
                        "company_name": "Acme Corp",
                    },
                    headers=headers,
                )
            async with app.state.database.session() as session:
                logs = await UsageLogRepository(session).list_for_user(user_id)
                return [
                    (log.operation, log.input_tokens, log.output_tokens, log.success)
                    for log in reversed(logs)
                ]

    assert asyncio.run(run()) == [
        ("match_analyze", 900, 150, True),
        ("match_optimize", 3200, 1000, True),
    ]
