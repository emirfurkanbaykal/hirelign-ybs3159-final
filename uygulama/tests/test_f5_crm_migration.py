"""F5-AC-44 (K-F5-1 = A): the CRM's own schema enters the engine's history as 012."""

import io
import re
from pathlib import Path

import pytest
from alembic import command
from alembic.script import ScriptDirectory

from tests.test_db_migrations import (
    POSTGRES,
    ROOT,
    TABLES,
    VERSIONS,
    config_for,
    names,
    offline_sql,
    sqlite_url,
    version_of,
)

CRM_TABLES = {
    "hl_activities",
    "hl_analysis_skills",
    "hl_campaigns",
    "hl_candidates",
    "hl_consents",
    "hl_declarations",
    "hl_messages",
    "hl_notes",
    "hl_recipients",
    "hl_reviews",
    "hl_sessions",
    "hl_skills",
    "hl_staff",
    "hl_tickets",
}


def test_migration_012_follows_011_and_the_history_has_one_head() -> None:
    script = ScriptDirectory(str(ROOT / "migrations"))
    revision = script.get_revision("012")

    assert (VERSIONS / "012_crm.py").is_file()
    assert revision is not None and revision.down_revision == "011"
    assert script.get_heads() == ["013"]


def test_on_sqlite_it_does_nothing_and_does_not_fail_in_both_directions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    database = tmp_path / "app.db"

    command.upgrade(config, "head")
    assert version_of(database) == ["013"]
    assert names(database) - {"alembic_version", "sqlite_sequence"} == TABLES

    command.downgrade(config, "011")
    assert version_of(database) == ["011"]
    assert names(database) - {"alembic_version", "sqlite_sequence"} == TABLES


def test_on_postgresql_it_builds_the_crm_schema_and_touches_no_engine_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sql = offline_sql(POSTGRES, tmp_path, monkeypatch, "011:012")

    assert "CREATE SCHEMA hirelign_crm" in sql
    assert set(re.findall(r"CREATE TABLE hirelign_crm\.(\w+)", sql)) == CRM_TABLES
    assert len(re.findall(r"CREATE TABLE ", sql)) == len(CRM_TABLES)  # none outside the schema
    assert set(re.findall(r"ALTER TABLE (\S+)", sql)) == {"hirelign_crm.hl_candidates"}
    assert "REFERENCES public.users(id) ON DELETE CASCADE" in sql  # erased too


def test_on_postgresql_the_downgrade_removes_only_the_crm_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = config_for(POSTGRES, tmp_path, monkeypatch)
    config.output_buffer = io.StringIO()
    command.downgrade(config, "012:011", sql=True)
    sql = config.output_buffer.getvalue()

    dropped = re.findall(r"DROP TABLE (\S+?);?\n", sql)
    assert {name.rstrip(";") for name in dropped} == {f"hirelign_crm.{t}" for t in CRM_TABLES}
    assert "DROP SCHEMA hirelign_crm" in sql and "CASCADE" not in sql
