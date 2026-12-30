"""F3 (kırmızı iskelet): M5, kariyer durumu beyanı (F3-SPEC §2.4, §3; K0 G-15).

Two columns on ``users`` (migration 010), like the marketing choice of 009: no new table, the
zero-retention audit keeps its four tables. Nothing goes to the CRM in F3.
"""

import ast
import logging
import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command
from fastapi.testclient import TestClient

from tests.test_db_migrations import config_for, sqlite_url

CAREER = "/api/v1/users/me/career"
PROFILE = "/api/v1/users/me"
EXPORT = "/api/v1/users/me/export"
VALUES = ("seeking", "applied", "interviewing", "hired", "paused")
USER_ID = uuid.uuid4().hex


def columns(path: Path) -> set[str]:
    with sqlite3.connect(path) as connection:
        return {row[1] for row in connection.execute("PRAGMA table_info(users)")}


# --- AC-13 --------------------------------------------------------------------------------------


def test_f3_ac13_migration_010_up_down_up_on_sqlite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    database = tmp_path / "app.db"
    command.upgrade(config, "009")
    assert "career_status" not in columns(database)

    command.upgrade(config, "010")

    assert {"career_status", "career_changed_at"} <= columns(database)
    with sqlite3.connect(database) as connection:
        connection.execute("INSERT INTO users (id) VALUES (?)", (USER_ID,))
        status, changed = connection.execute(
            "SELECT career_status, career_changed_at FROM users"
        ).fetchone()
        assert status is None and changed is None  # a new account has declared nothing
        connection.execute("UPDATE users SET career_status = 'seeking'")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE users SET career_status = 'bogus'")

    command.downgrade(config, "009")
    assert not {"career_status", "career_changed_at"} & columns(database)

    command.upgrade(config, "010")
    assert {"career_status", "career_changed_at"} <= columns(database)


# --- AC-14 (G-15) -------------------------------------------------------------------------------


def test_f3_ac14_the_audit_keeps_its_four_tables_and_accepts_the_new_columns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy import create_engine, inspect

    from app.core.database import Base
    from app.db import models
    from app.db.audit import ALLOWED_TABLES, assert_zero_data_retention, audit_connection

    assert (
        frozenset({"users", "api_keys", "usage_logs", "vault_items", "crm_outbox"})
        == ALLOWED_TABLES
    )
    assert {"career_status", "career_changed_at"} <= set(models.User.__table__.columns.keys())
    assert_zero_data_retention(Base.metadata)

    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    command.upgrade(config, "head")
    engine = create_engine(f"sqlite:///{tmp_path / 'app.db'}")
    try:
        with engine.connect() as connection:
            assert audit_connection(connection) == []
            names = {column["name"] for column in inspect(connection).get_columns("users")}
            assert {"career_status", "career_changed_at"} <= names
    finally:
        engine.dispose()


def test_f3_ac14_a_separate_career_table_would_still_be_refused() -> None:
    """Guard (green today): the decision was a column, the audit must not have been widened."""
    from sqlalchemy import String

    from app.db.audit import ColumnFact, audit_columns

    problems = audit_columns(
        [ColumnFact("career_statuses", "status", String(16))], ["career_statuses"]  # type: ignore[arg-type]
    )
    assert any("not allowed" in problem for problem in problems)


# --- AC-15 / AC-16 / AC-17 ----------------------------------------------------------------------


def test_f3_ac15_each_declaration_is_kept_shown_and_dated_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from tests.match_helpers import make_match_app

    match = make_match_app(tmp_path, monkeypatch)
    with caplog.at_level(logging.DEBUG), TestClient(match.app) as client:
        h = match.headers
        seen = []
        for value in VALUES:
            reply = client.put(CAREER, headers=h, json={"status": value})
            assert reply.status_code == 200, reply.text
            assert reply.headers["Cache-Control"] == "no-store"
            profile = client.get(PROFILE, headers=h).json()
            seen.append((reply.json()["status"], profile["career_status"]))
            assert profile["career_changed_at"] is not None
        first = client.put(CAREER, headers=h, json={"status": "paused"}).json()
        again = client.put(CAREER, headers=h, json={"status": "paused"}).json()
        cleared = client.put(CAREER, headers=h, json={"status": None}).json()

    assert seen == [(value, value) for value in VALUES]
    assert first["changed_at"] == again["changed_at"]  # the same value is no change
    assert cleared["status"] is None and cleared["changed_at"] is not None
    logged = caplog.text.replace(CAREER, "")
    for value in VALUES:  # AC-17: the value is never logged
        assert f"={value}" not in logged and f"'{value}'" not in logged, value
        assert f" {value} " not in logged and f'"{value}"' not in logged, value


@pytest.mark.parametrize(
    "body", [{"status": "bogus"}, {"status": "seeking", "note": "x"}, {}, {"status": 1}]
)
def test_f3_ac15_a_bad_declaration_is_refused(
    body: dict[str, object], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.match_helpers import make_match_app

    match = make_match_app(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        reply = client.put(CAREER, headers=match.headers, json=body)
    assert reply.status_code == 422


def test_f3_ac15_it_needs_a_token_but_not_the_consent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.match_helpers import make_match_app

    match = make_match_app(tmp_path, monkeypatch, consent=False)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        anonymous = client.put(CAREER, json={"status": "seeking"})
        declared = client.put(CAREER, headers=match.headers, json={"status": "seeking"})
    assert anonymous.status_code == 401
    assert declared.status_code == 200


def test_f3_ac16_it_is_in_the_copy_and_stays_when_the_consent_is_withdrawn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.match_helpers import make_match_app

    match = make_match_app(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        h = match.headers
        client.put(CAREER, headers=h, json={"status": "interviewing"})
        exported = client.get(EXPORT, headers=h).json()
        client.delete("/api/v1/consent/me", headers=h)
        after = client.get(PROFILE, headers=h).json()

    assert exported["account"]["career_status"] == "interviewing"
    assert exported["account"]["career_changed_at"] is not None
    assert after["career_status"] == "interviewing"


# --- AC-18 --------------------------------------------------------------------------------------


def test_f3_ac18_nothing_leaves_the_engine_in_f3(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api.dependencies import get_http_client
    from tests.test_jobs import FakeHttp
    from tests.test_vault import vault_app

    http = FakeHttp({})
    match = vault_app(tmp_path, monkeypatch, http)
    match.app.dependency_overrides[get_http_client] = lambda: http
    with TestClient(match.app, raise_server_exceptions=False) as client:
        reply = client.put(CAREER, headers=match.headers, json={"status": "hired"})
    assert reply.status_code == 200
    assert http.requests == []


def test_f3_ac18_the_career_route_does_not_import_the_crm() -> None:
    source = Path(__file__).resolve().parents[1] / "app" / "api" / "routes" / "users.py"
    text = source.read_text(encoding="utf-8")
    tree = ast.parse(text)
    imported = [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    imported += [
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    ]
    assert "/me/career" in text
    assert not [name for name in imported if "crm" in name.lower()]
