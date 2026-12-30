"""F5 (kırmızı): CRM settings, the ``crm_outbox`` table, migration 011, the privacy audit.

spec/F5-SPEC.md §3, §4.5 · F5-AC-1 to F5-AC-5. No CRM is called.
"""

import sqlite3
from pathlib import Path
from typing import Any, cast

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from pydantic import SecretStr, ValidationError
from sqlalchemy import CheckConstraint, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.types import TypeEngine

from app.core.config import Settings
from app.core.database import Base
from app.db import audit
from tests.crm_fake import ENGINE_KEY
from tests.test_db_migrations import (
    PASSWORD,
    POSTGRES,
    ROOT,
    VERSIONS,
    config_for,
    names,
    offline_sql,
    sqlite_url,
    version_of,
)

VAULT = "_BHXQVih13E0qlcbjtfAwYUBUw8OYUll9kK5kEwuM9s="
OUTBOX_COLUMNS = {
    "id",
    "event_id",
    "user_id",
    "action",
    "sealed",
    "attempts",
    "next_attempt_at",
    "occurred_at",
    "created_at",
    "last_error",
}


def settings(**values: object) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        cors_allowed_origins="http://localhost:8501",
        **values,  # type: ignore[arg-type]
    )


# === F5-AC-1: the settings, the key stays on the server ===============================


def test_crm_is_off_by_default_and_on_only_with_url_key_and_vault_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ENGINE_KEY", raising=False)
    monkeypatch.delenv("CRM_BASE_URL", raising=False)
    plain = settings()
    assert plain.crm_base_url is None and plain.engine_key is None
    assert plain.crm_enabled is False

    url = "http://127.0.0.1:8020"
    key = SecretStr(ENGINE_KEY)
    vault = SecretStr(VAULT)
    assert settings(crm_base_url=url, engine_key=key).crm_enabled is False  # no vault key
    assert settings(crm_base_url=url, vault_key=vault).crm_enabled is False  # no engine key
    assert settings(engine_key=key, vault_key=vault).crm_enabled is False  # no url
    assert settings(crm_base_url=url, engine_key=key, vault_key=vault).crm_enabled is True


def test_an_http_crm_address_is_refused_in_production_and_https_is_accepted(
    clean_env: pytest.MonkeyPatch,
) -> None:
    from app.core.config import ConfigurationError, load_settings
    from tests.test_config import PRODUCTION_ENV, _set_env

    _set_env(clean_env, **PRODUCTION_ENV, CRM_BASE_URL="http://crm.ornek.com")
    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)
    assert "CRM_BASE_URL" in str(error.value)

    clean_env.setenv("CRM_BASE_URL", "https://crm.ornek.com")
    assert load_settings(env_file=None).crm_base_url == "https://crm.ornek.com"


def test_the_defaults_of_the_sender(monkeypatch: pytest.MonkeyPatch) -> None:
    chosen = settings()
    assert chosen.crm_send_occurred_at is False
    assert chosen.crm_poll_seconds == 5
    assert chosen.crm_timeout_seconds == 5
    assert chosen.crm_batch_size == 50
    assert chosen.crm_max_attempts == 12
    assert chosen.crm_retry_base_seconds == 2
    assert chosen.crm_retry_max_seconds == 21600


def test_the_engine_key_comes_from_the_environment_and_is_never_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENGINE_KEY", ENGINE_KEY)
    monkeypatch.setenv("CRM_BASE_URL", "http://127.0.0.1:8020")
    chosen = settings()

    assert chosen.engine_key is not None
    assert chosen.engine_key.get_secret_value() == ENGINE_KEY
    assert chosen.crm_base_url == "http://127.0.0.1:8020"
    assert ENGINE_KEY not in repr(chosen) and ENGINE_KEY not in str(chosen)


def test_only_an_http_address_is_a_crm_address() -> None:
    with pytest.raises(ValidationError) as error:
        settings(crm_base_url="ftp://crm.ornek.com", engine_key=SecretStr(ENGINE_KEY))
    assert ENGINE_KEY not in str(error.value)
    assert settings(crm_base_url="https://crm.ornek.com").crm_base_url == "https://crm.ornek.com"


def test_the_env_example_names_the_crm_settings_with_empty_values() -> None:
    lines = (ROOT / ".env.example").read_text("utf-8").splitlines()

    assert "ENGINE_KEY=" in lines and "CRM_BASE_URL=" in lines


# === F5-AC-2: the table and the column ================================================


def test_the_outbox_table_has_exactly_the_columns_of_the_spec() -> None:
    from app.db.models import CrmOutbox

    table = Base.metadata.tables[CrmOutbox.__tablename__]
    columns: dict[str, Any] = {column.name: column for column in table.columns}  # types vary

    assert table.name == "crm_outbox"
    assert set(columns) == OUTBOX_COLUMNS
    assert isinstance(columns["sealed"].type, LargeBinary) and not columns["sealed"].nullable
    assert columns["event_id"].type.length == 80 and not columns["event_id"].nullable
    assert columns["event_id"].unique or any(
        isinstance(item, UniqueConstraint) and [c.name for c in item.columns] == ["event_id"]
        for item in table.constraints
    )
    assert not columns["user_id"].foreign_keys and not columns["user_id"].nullable  # C5: erase
    assert columns["action"].type.length == 16
    assert columns["last_error"].nullable and columns["last_error"].type.length == 32
    assert not columns["next_attempt_at"].nullable and columns["next_attempt_at"].type.timezone
    assert not columns["occurred_at"].nullable and columns["occurred_at"].type.timezone
    checks = " ".join(
        str(item.sqltext) for item in table.constraints if isinstance(item, CheckConstraint)
    )
    for action in ("'activity'", "'consent'", "'career'", "'erase'"):
        assert action in checks


def test_the_account_learns_the_id_the_crm_gave_it() -> None:

    column = Base.metadata.tables["users"].c.crm_ref
    assert column.nullable and isinstance(column.type, String) and column.type.length == 64


# === F5-AC-3: zero data retention, widened by one sealed column only ==================


def test_the_audit_allows_the_outbox_and_its_one_sealed_column() -> None:
    import app.db.models  # noqa: F401  (registers the tables)

    assert "crm_outbox" in audit.ALLOWED_TABLES
    assert ("crm_outbox", "sealed") in audit.SEALED_COLUMNS
    assert "crm_outbox" in Base.metadata.tables
    assert audit.audit_metadata(Base.metadata) == []


def test_the_audit_still_refuses_free_text_and_a_second_binary_column_in_the_outbox() -> None:
    facts = [
        audit.ColumnFact("crm_outbox", "note", cast("TypeEngine[object]", Text())),
        audit.ColumnFact("crm_outbox", "copy", cast("TypeEngine[object]", LargeBinary())),
    ]

    problems = audit.audit_columns(facts, ["crm_outbox"])

    assert len(problems) == 2, problems  # the table itself is allowed now


# === F5-AC-4: migration 011 ===========================================================


def test_migration_011_follows_010() -> None:
    script = ScriptDirectory(str(ROOT / "migrations"))
    revision = script.get_revision("011")

    assert (VERSIONS / "011_crm_outbox.py").is_file()
    assert revision is not None and revision.down_revision == "010"
    assert (revision.doc or "").split(" ")[0] == "crm"


def test_the_upgrade_creates_the_outbox_and_the_column_and_the_downgrade_removes_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    database = tmp_path / "app.db"

    command.upgrade(config, "head")
    assert "crm_outbox" in names(database) and version_of(database) == ["013"]
    with sqlite3.connect(database) as connection:
        user_columns = {row[1] for row in connection.execute("PRAGMA table_info(users)")}
        outbox_columns = {row[1] for row in connection.execute("PRAGMA table_info(crm_outbox)")}
        indexes = {row[1] for row in connection.execute("PRAGMA index_list(crm_outbox)")}
    assert "crm_ref" in user_columns
    assert outbox_columns == OUTBOX_COLUMNS
    assert {"ix_crm_outbox_user_id", "ix_crm_outbox_next_attempt_at"} <= indexes

    command.downgrade(config, "010")
    assert "crm_outbox" not in names(database) and version_of(database) == ["010"]
    with sqlite3.connect(database) as connection:
        user_columns = {row[1] for row in connection.execute("PRAGMA table_info(users)")}
    assert "crm_ref" not in user_columns


def test_the_postgresql_sql_of_011_has_a_bytea_column_and_no_foreign_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sql = offline_sql(POSTGRES, tmp_path, monkeypatch, "010:011")

    assert "CREATE TABLE crm_outbox" in sql
    outbox = sql[sql.index("CREATE TABLE crm_outbox") :].split(";")[0]
    assert "BYTEA" in outbox and "event_id VARCHAR(80)" in outbox
    assert "REFERENCES" not in outbox  # the erase row outlives the account
    assert "crm_ref VARCHAR(64)" in sql
    assert PASSWORD not in sql and "db.internal" not in sql


# === F5-AC-5: N1 on the engine side ===================================================


def test_sqlite_reaches_the_head_and_has_no_crm_table_but_the_outbox(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    command.upgrade(config_for(sqlite_url(tmp_path), tmp_path, monkeypatch), "head")

    crm_tables = {name for name in names(tmp_path / "app.db") if "crm" in name}
    assert crm_tables == {"crm_outbox"}
