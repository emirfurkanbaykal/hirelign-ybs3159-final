"""The migrations: a version history, applied by Alembic, on an asynchronous engine, with a gate."""

import ast
import io
import logging
import re
import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.util.exc import CommandError
from sqlalchemy import Column, Integer, Table, Text, create_engine, inspect

from app.core.config import ConfigurationError
from app.core.database import Base
from app.core.usage import USAGE_OPERATIONS
from app.db.audit import SchemaPrivacyError, audit_metadata

ROOT = Path(__file__).resolve().parent.parent
VERSIONS = ROOT / "migrations" / "versions"
PASSWORD = "hunter2-SECRET-password"
POSTGRES = f"postgresql+asyncpg://probe_user:{PASSWORD}@db.internal:5432/probe_db"
TABLES = {"users", "api_keys", "usage_logs", "vault_items", "crm_outbox"}


def config_for(url: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    """An Alembic configuration that uses ``url`` and a working folder of its own (no .env)."""
    monkeypatch.chdir(tmp_path)
    if url is None:
        monkeypatch.delenv("DATABASE_URL", raising=False)
    else:
        monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.attributes["configure_logger"] = False  # do not take over the logging of the tests
    return config


def sqlite_url(tmp_path: Path, name: str = "app.db") -> str:
    return f"sqlite+aiosqlite:///{tmp_path / name}"


def names(path: Path) -> set[str]:
    """The tables of a SQLite file (read with the standard library: this is a test)."""
    with sqlite3.connect(path) as connection:
        rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row[0] for row in rows}


def version_of(path: Path) -> list[str]:
    with sqlite3.connect(path) as connection:
        return [row[0] for row in connection.execute("SELECT version_num FROM alembic_version")]


# === a version history, applied by the tool ===========================================


def test_the_migrations_are_the_initial_schema_credentials_match_operations_and_consent() -> None:
    script = ScriptDirectory(str(ROOT / "migrations"))

    revisions = list(script.walk_revisions())
    assert [revision.revision for revision in revisions] == [
        "013",
        "012",
        "011",
        "010",
        "009",
        "008",
        "007",
        "006",
        "005",
        "004",
        "003",
        "002",
        "001",
    ]
    assert [revision.down_revision for revision in revisions] == [
        "012",
        "011",
        "010",
        "009",
        "008",
        "007",
        "006",
        "005",
        "004",
        "003",
        "002",
        "001",
        None,
    ]
    docs = [revision.doc or "" for revision in revisions]
    assert [doc.split(":")[0].split(" ")[0] for doc in docs] == [
        "onboarding",
        "crm",
        "crm",
        "career",
        "evidence",
        "usage",
        "roles",
        "accounts",
        "the",
        "consent",
        "usage",
        "credentials",
        "initial",
    ]
    assert script.get_current_head() == "013"
    for name in (
        "001_initial_schema",
        "002_credentials",
        "003_match_operations",
        "004_consent_retention",
        "005_vault",
        "006_email_identity",
        "007_roles_and_saved_jobs",
        "008_interview_operations",
        "009_evidence_marketing",
        "010_career_status",
        "011_crm_outbox",
        "012_crm",
        "013_onboarding",
    ):
        assert (VERSIONS / f"{name}.py").is_file()


def test_every_migration_file_is_numbered_and_the_history_is_one_line() -> None:
    files = sorted(path.name for path in VERSIONS.glob("*.py"))
    script = ScriptDirectory(str(ROOT / "migrations"))
    chain = list(script.walk_revisions())

    assert all(re.fullmatch(r"\d{3}_[a-z0-9_]+\.py", name) for name in files)
    assert [name[:3] for name in files] == sorted(revision.revision for revision in chain)
    assert len(script.get_heads()) == 1  # no fork
    assert all(not revision.branch_labels for revision in chain)


def test_upgrade_head_creates_the_tables_and_records_the_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    command.upgrade(config_for(sqlite_url(tmp_path), tmp_path, monkeypatch), "head")

    assert names(tmp_path / "app.db") == TABLES | {"alembic_version"}
    assert version_of(tmp_path / "app.db") == ["013"]


def test_upgrading_again_changes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)

    command.upgrade(config, "head")
    command.upgrade(config, "head")

    assert version_of(tmp_path / "app.db") == ["013"] and names(tmp_path / "app.db") == TABLES | {
        "alembic_version"
    }


def test_downgrade_undoes_it_and_it_can_be_done_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)

    command.upgrade(config, "head")
    command.downgrade(config, "base")
    assert (
        names(tmp_path / "app.db") == {"alembic_version"} and version_of(tmp_path / "app.db") == []
    )
    command.upgrade(config, "head")

    assert names(tmp_path / "app.db") == TABLES | {"alembic_version"}


def test_the_migration_and_the_models_describe_the_same_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)

    command.upgrade(config, "head")

    command.check(config)  # raises if the models would need a new migration


def test_a_schema_that_differs_from_the_models_is_detected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control of the test above: the check can fail."""
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    command.upgrade(config, "head")
    with sqlite3.connect(tmp_path / "app.db") as connection:
        connection.execute("DROP INDEX ix_api_keys_key_prefix")

    with pytest.raises(CommandError):
        command.check(config)


def test_the_migrated_schema_has_the_same_columns_indexes_and_keys_as_the_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    migrated, created = tmp_path / "migrated.db", tmp_path / "created.db"
    command.upgrade(config_for(sqlite_url(tmp_path, "migrated.db"), tmp_path, monkeypatch), "head")
    engine = create_engine(f"sqlite:///{created}")
    Base.metadata.create_all(engine)

    def shape(path: Path) -> dict[str, object]:
        inspector = inspect(create_engine(f"sqlite:///{path}"))
        return {
            table: {
                # (an added column goes to the end of the table: the order is not the schema)
                "columns": sorted(
                    (c["name"], str(c["type"]), c["nullable"]) for c in inspector.get_columns(table)
                ),
                "indexes": sorted(
                    (i["name"], tuple(i["column_names"]), bool(i["unique"]))
                    for i in inspector.get_indexes(table)
                ),
                "foreign_keys": sorted(
                    (
                        f["name"],
                        tuple(f["constrained_columns"]),
                        f["referred_table"],
                        f["options"].get("ondelete"),
                    )
                    for f in inspector.get_foreign_keys(table)
                ),
                "checks": sorted(str(c["name"]) for c in inspector.get_check_constraints(table)),
                "unique": sorted(str(u["name"]) for u in inspector.get_unique_constraints(table)),
            }
            for table in sorted(TABLES)
        }

    assert shape(migrated) == shape(created)


# === the migration tool is asynchronous and keeps the URL secret ======================


def test_the_environment_uses_the_applications_asynchronous_engine() -> None:
    source = (ROOT / "migrations" / "env.py").read_text("utf-8")
    imports = {
        node.module for node in ast.walk(ast.parse(source)) if isinstance(node, ast.ImportFrom)
    }

    assert "app.core.database" in imports and "asyncio.run(run_migrations_online())" in source
    assert "create_engine(load_database_settings()" in source
    assert "engine_from_config" not in source and "sqlalchemy.url" not in source


def test_there_is_no_database_url_in_the_ini_file() -> None:
    ini = (ROOT / "alembic.ini").read_text("utf-8")

    assert not re.search(r"^\s*sqlalchemy\.url\s*=", ini, flags=re.M)
    assert "://" not in re.sub(r"#.*", "", ini)  # no URL outside the comments


def test_the_url_comes_from_the_environment_not_from_the_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    command.upgrade(config_for(sqlite_url(tmp_path, "from-env.db"), tmp_path, monkeypatch), "head")

    assert (tmp_path / "from-env.db").is_file()


def test_without_a_url_the_default_local_file_is_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    command.upgrade(config_for(None, tmp_path, monkeypatch), "head")

    assert names(tmp_path / "local_data" / "cookiez.db") == TABLES | {"alembic_version"}


@pytest.mark.parametrize(
    "url",
    [
        f"postgresql://u:{PASSWORD}@h/db",
        f"sqlite:///{PASSWORD}.db",
        f"mysql+aiomysql://u:{PASSWORD}@h/db",
    ],
)
def test_a_synchronous_driver_stops_the_migration_and_the_error_has_no_url(
    url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ConfigurationError) as error:
        command.upgrade(config_for(url, tmp_path, monkeypatch), "head")

    assert PASSWORD not in str(error.value) and "asynchronous" in str(error.value)


def test_the_migration_does_not_print_the_url(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    url = sqlite_url(tmp_path, f"{PASSWORD}.db")
    with caplog.at_level(logging.DEBUG):
        command.upgrade(config_for(url, tmp_path, monkeypatch), "head")
        command.current(config_for(url, tmp_path, monkeypatch))
        command.history(config_for(url, tmp_path, monkeypatch))

    out = capsys.readouterr()
    assert PASSWORD not in caplog.text and PASSWORD not in out.out and PASSWORD not in out.err


# === offline: the SQL of the migration, for both databases ============================


def offline_sql(
    url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, revision: str = "head"
) -> str:
    config = config_for(url, tmp_path, monkeypatch)
    config.output_buffer = io.StringIO()
    command.upgrade(config, revision, sql=True)
    return config.output_buffer.getvalue()


def test_the_sql_of_the_first_migration_for_sqlite_is_written_without_a_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sql = offline_sql(sqlite_url(tmp_path, "does-not-exist.db"), tmp_path, monkeypatch, "001")

    assert (
        "CREATE TABLE users" in sql
        and "CREATE TABLE api_keys" in sql
        and "CREATE TABLE usage_logs" in sql
    )
    assert not (tmp_path / "does-not-exist.db").exists()


def test_sqlite_needs_a_live_database_to_add_a_constraint_so_its_sql_cannot_be_written_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SQLite rebuilds the table (batch mode), which means reading it: PostgreSQL just alters it."""
    with pytest.raises(CommandError, match="batch mode"):
        offline_sql(sqlite_url(tmp_path), tmp_path, monkeypatch, "head")


def test_the_credentials_are_added_to_postgresql_with_plain_alter_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sql = offline_sql(POSTGRES, tmp_path, monkeypatch, "001:002")

    assert "ALTER TABLE users ADD COLUMN username VARCHAR(32)" in sql
    assert "ALTER TABLE users ADD COLUMN password_hash VARCHAR(128)" in sql
    assert "ALTER TABLE users ADD COLUMN password_changed_at TIMESTAMP WITH TIME ZONE" in sql
    assert "ADD CONSTRAINT uq_users_username UNIQUE (username)" in sql
    assert "ck_users_username_is_a_handle" in sql and "NOT LIKE '%@%'" in sql
    assert "ck_users_password_hash_is_a_hash" in sql and "ck_users_credentials_come_together" in sql
    assert "DROP TABLE" not in sql  # PostgreSQL never rebuilds the table
    assert PASSWORD not in sql and "db.internal" not in sql


def test_the_sql_for_postgresql_uses_native_types_and_portable_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sql = offline_sql(POSTGRES, tmp_path, monkeypatch)

    assert "id UUID NOT NULL" in sql and "BIGSERIAL" in sql
    assert "ON DELETE CASCADE" in sql and "ON DELETE SET NULL" in sql
    # Every default, counted: one wrong column among several must not hide behind the others.
    assert sql.count("TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL") == 7
    assert sql.count("BOOLEAN DEFAULT true NOT NULL") == 2
    assert "CURRENT_TIMESTAMP" not in sql and not re.search(r"BOOLEAN DEFAULT [01]\b", sql)
    assert PASSWORD not in sql and "db.internal" not in sql


def test_the_generated_sql_has_no_table_or_column_for_a_candidates_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 012 is the CRM's own schema (hirelign_crm), not the engine's: test_f5_crm_migration.py checks
    # that it creates nothing outside that schema, so the engine's rule is read up to 011.
    for url, revision in ((sqlite_url(tmp_path), "001"), (POSTGRES, "011")):
        sql = re.sub(
            r"'[^']*'", "''", offline_sql(url, tmp_path, monkeypatch, revision).lower()
        )  # names, not values

        # The binary columns are the sealed vault item (005) and the sealed outbox body (011).
        binary = re.findall(r"\b(text|json|jsonb|bytea|blob|clob)\b", sql)
        assert binary == ([] if url != POSTGRES else ["bytea", "bytea"]), url
        if url != POSTGRES:
            assert "vault_items" not in sql, url
        assert not re.search(
            r"\b(email|phone|resume|cv_|job_posting|candidate|cover_letter)\b", sql
        ), url


# === the migration is a snapshot, and a gate keeps the rules ==========================


def test_a_migration_does_not_import_the_application() -> None:
    for path in VERSIONS.glob("*.py"):
        imported = {
            alias.name.split(".")[0]
            for node in ast.walk(ast.parse(path.read_text("utf-8")))
            if isinstance(node, ast.Import)
            for alias in node.names
        } | {
            node.module.split(".")[0]
            for node in ast.walk(ast.parse(path.read_text("utf-8")))
            if isinstance(node, ast.ImportFrom) and node.module
        }
        assert "app" not in imported, path.name  # the models change; an applied migration must not


def test_the_migrated_schema_is_checked_for_zero_data_retention(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    command.upgrade(config_for(sqlite_url(tmp_path), tmp_path, monkeypatch), "head")

    engine = create_engine(f"sqlite:///{tmp_path / 'app.db'}")
    metadata = Base.metadata.__class__()
    metadata.reflect(bind=engine)
    assert audit_metadata(metadata) == []
    assert not any(
        isinstance(column.type, Text)
        for table in metadata.tables.values()
        for column in table.columns
    )


def test_a_model_that_could_hold_a_cv_stops_every_migration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = config_for(sqlite_url(tmp_path), tmp_path, monkeypatch)
    table = Table(
        "resumes", Base.metadata, Column("id", Integer, primary_key=True), Column("raw_text", Text)
    )
    try:
        with pytest.raises(SchemaPrivacyError) as error:
            command.upgrade(config, "head")
    finally:
        Base.metadata.remove(table)

    assert "table 'resumes' is not allowed" in str(error.value) and "'resumes.raw_text'" in str(
        error.value
    )
    assert not (tmp_path / "app.db").exists() or "resumes" not in names(tmp_path / "app.db")


def test_the_operations_of_the_migrations_are_those_of_the_model() -> None:
    first = (VERSIONS / "001_initial_schema.py").read_text("utf-8")
    third = (VERSIONS / "003_match_operations.py").read_text("utf-8")
    last = (VERSIONS / "008_interview_operations.py").read_text("utf-8")

    assert all(f"'{operation}'" in first for operation in USAGE_OPERATIONS[:7])  # the first seven
    assert all(f'"{operation}"' in third for operation in USAGE_OPERATIONS[:9])  # the first nine
    assert all(f'"{operation}"' in last for operation in USAGE_OPERATIONS)  # all of them, now
