"""Zero data retention: the database has no place for a candidate's CV (models and data)."""

from typing import Any

import pytest
from sqlalchemy import (
    JSON,
    Column,
    Integer,
    LargeBinary,
    MetaData,
    PickleType,
    String,
    Table,
    Text,
    UnicodeText,
    text,
)
from sqlalchemy.types import TypeEngine

from app.core.database import Base, Database
from app.db.audit import (
    ALLOWED_TABLES,
    FORBIDDEN_WORDS,
    MAX_STRING_LENGTH,
    SchemaPrivacyError,
    assert_zero_data_retention,
    audit_connection,
    audit_metadata,
)
from tests.db_helpers import fresh_database

pytestmark = pytest.mark.anyio


def metadata_with(*columns: Column[Any], table: str = "users") -> MetaData:
    metadata = MetaData()
    Table(table, metadata, Column("id", Integer, primary_key=True), *columns)
    return metadata


# === the real schema ==================================================================


def test_the_models_pass_the_audit() -> None:
    assert audit_metadata(Base.metadata) == []
    assert_zero_data_retention(Base.metadata)


def test_the_database_has_exactly_the_three_non_personal_tables() -> None:
    assert (
        set(Base.metadata.tables)
        == ALLOWED_TABLES
        == {
            "users",
            "api_keys",
            "usage_logs",
            "vault_items",
            # F5 (E114): the CRM outbox, its body sealed and deleted once delivered.
            "crm_outbox",
        }
    )


def test_no_table_is_one_of_the_forbidden_kinds() -> None:
    for forbidden in (
        "resumes",
        "cvs",
        "job_postings",
        "matches",
        "scores",
        "cover_letters",
        "documents",
        "candidates",
    ):
        assert forbidden not in Base.metadata.tables


def test_every_column_is_an_id_a_short_string_a_number_a_flag_or_a_time() -> None:
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            kind = column.type
            if (table.name, column.name) in {("vault_items", "sealed"), ("crm_outbox", "sealed")}:
                assert isinstance(kind, LargeBinary)  # the two sealed columns (E114)
                continue
            assert not isinstance(
                kind, (Text, JSON, LargeBinary, PickleType)
            ), f"{table.name}.{column.name}"
            if isinstance(kind, String):
                assert (
                    kind.length is not None and kind.length <= MAX_STRING_LENGTH
                ), f"{table.name}.{column.name}"


def test_no_name_in_the_schema_is_a_word_of_a_cv_or_a_contact_detail() -> None:
    for table in Base.metadata.sorted_tables:
        words = {
            w for name in (table.name, *(c.name for c in table.columns)) for w in name.split("_")
        }
        assert not words & FORBIDDEN_WORDS, (table.name, words & FORBIDDEN_WORDS)


@pytest.mark.parametrize(
    "name", ["pass_port", "web_site", "git_hub", "linked_in", "birth_day", "e_mail"]
)
def test_a_forbidden_word_split_in_two_is_still_caught(name: str) -> None:
    """Neither half is a forbidden word; together they are one."""
    problems = audit_metadata(metadata_with(Column(name, String(50))))

    assert any(f"'users.{name}'" in problem and "forbidden word" in problem for problem in problems)


@pytest.mark.parametrize(
    "name", ["last_used_at", "created_at", "key_prefix", "input_tokens", "success"]
)
def test_harmless_names_are_not_flagged_by_the_joined_words(name: str) -> None:
    assert audit_metadata(metadata_with(Column(name, Integer()))) == []


def test_an_account_has_a_handle_and_a_password_hash_but_no_name_no_email_and_no_phone() -> None:
    assert {column.name for column in Base.metadata.tables["users"].columns} == {
        "id", "plan", "monthly_token_quota", "is_active", "username", "password_hash",
        "password_changed_at", "consent_policy_version", "consent_timestamp", "created_at",
        "updated_at", "login_hash", "identity_verified_at", "role",
        "marketing_opt_in", "marketing_changed_at", "career_status", "career_changed_at",
        "onboarding_done_at",
        "crm_ref",  # F5: the CRM's candidate id, a short opaque string (E115)
    }  # fmt: skip


def test_a_handle_is_allowed_because_it_is_a_pseudonym_not_a_name() -> None:
    """The one deliberate change of the rules (card S5-3): 'username' is no longer forbidden."""
    assert audit_metadata(metadata_with(Column("username", String(32)))) == []
    assert "username" not in FORBIDDEN_WORDS


@pytest.mark.parametrize("name", ["name", "user_name", "full_name", "display_name", "nickname"])
def test_every_other_kind_of_name_is_still_forbidden(name: str) -> None:
    problems = audit_metadata(metadata_with(Column(name, String(32))))

    assert any(f"'users.{name}'" in problem for problem in problems)


def test_a_password_hash_and_the_time_of_the_last_change_are_the_only_password_columns() -> None:
    assert audit_metadata(metadata_with(Column("password_hash", String(128)))) == []
    assert audit_metadata(metadata_with(Column("password_changed_at", Integer()))) == []


@pytest.mark.parametrize(
    "name",
    [
        "password", "plain_password", "password_plain", "user_password", "new_password",
        "passwd", "pwd", "secret", "api_secret", "plaintext_password", "cleartext",
    ],
)  # fmt: skip
def test_a_column_that_could_hold_a_password_in_the_clear_is_flagged(name: str) -> None:
    problems = audit_metadata(metadata_with(Column(name, String(64))))

    assert problems, name


def test_a_password_column_in_another_table_is_flagged_even_if_it_is_called_password_hash() -> None:
    problems = audit_metadata(
        metadata_with(Column("password_hash", String(128)), table="usage_logs")
    )

    assert any("holds a password" in problem for problem in problems)


async def test_the_schema_the_database_really_has_passes_the_same_audit() -> None:
    async with fresh_database() as database, database.engine.connect() as connection:
        assert await connection.run_sync(audit_connection) == []


# === the audit can fail: tables, names, types =========================================


@pytest.mark.parametrize(
    "table",
    [
        "resumes",
        "cvs",
        "job_postings",
        "matches",
        "scores",
        "cover_letters",
        "optimizations",
        "documents",
        "candidates",
        "embeddings",
        "parsed_cvs",
        "uploads",
        "sessions",
    ],
)
def test_a_table_for_candidate_data_or_any_unlisted_table_is_flagged(table: str) -> None:
    problems = audit_metadata(metadata_with(table=table))

    assert any(f"table '{table}' is not allowed" in problem for problem in problems)


@pytest.mark.parametrize(
    "name",
    [
        "email",
        "phone",
        "name",
        "full_name",
        "first_name",
        "last_name",
        "display_name",
        "address",
        "cv_text",
        "resume_json",
        "raw_text",
        "parsed_cv",
        "job_title",
        "skills",
        "summary",
        "contact",
        "linkedin",
        "github",
        "score",
        "cover_letter",
        "embedding",
        "prompt",
        "response",
        "content",
        "body",
        "document",
        "file_name",
    ],
)
def test_a_column_named_for_candidate_data_is_flagged(name: str) -> None:
    problems = audit_metadata(metadata_with(Column(name, String(50))))

    assert any(f"'users.{name}'" in problem and "forbidden word" in problem for problem in problems)


@pytest.mark.parametrize(
    "kind",
    [
        Text(),
        UnicodeText(),
        JSON(),
        LargeBinary(),
        PickleType(),
        String(),
        String(256),
        String(10_000),
    ],
)
def test_a_column_that_could_hold_a_document_is_flagged(kind: TypeEngine[Any]) -> None:
    problems = audit_metadata(metadata_with(Column("note_id", kind)))

    assert any("'users.note_id'" in problem for problem in problems)


@pytest.mark.parametrize("kind", [String(1), String(64), String(MAX_STRING_LENGTH), Integer()])
def test_a_short_string_or_a_number_is_fine(kind: TypeEngine[Any]) -> None:
    assert audit_metadata(metadata_with(Column("harmless", kind))) == []


def test_the_error_lists_every_problem_at_once() -> None:
    metadata = MetaData()
    Table("resumes", metadata, Column("id", Integer, primary_key=True), Column("raw_text", Text))

    with pytest.raises(SchemaPrivacyError) as error:
        assert_zero_data_retention(metadata)

    message = str(error.value)
    assert (
        "table 'resumes' is not allowed" in message
        and "'resumes.raw_text'" in message
        and "forbidden word" in message
    )


def test_the_migration_tables_own_bookkeeping_is_not_a_violation() -> None:
    metadata = MetaData()
    Table("alembic_version", metadata, Column("version_num", String(32), primary_key=True))

    assert audit_metadata(metadata) == []


# === the audit of the data itself catches what a migration did not intend =============


async def test_a_table_made_by_hand_outside_the_migrations_is_caught_in_the_database() -> None:
    async with fresh_database() as database:
        async with database.engine.begin() as connection:
            await connection.execute(
                text("CREATE TABLE candidate_notes (id INTEGER PRIMARY KEY, body TEXT)")
            )
        async with database.engine.connect() as connection:
            problems = await connection.run_sync(audit_connection)

    assert any("table 'candidate_notes' is not allowed" in p for p in problems)
    assert any("'candidate_notes.body'" in p for p in problems)


async def test_a_text_column_added_by_hand_to_an_allowed_table_is_caught_too() -> None:
    async with fresh_database() as database:
        async with database.engine.begin() as connection:
            await connection.execute(text("ALTER TABLE users ADD COLUMN notes TEXT"))
        async with database.engine.connect() as connection:
            problems = await connection.run_sync(audit_connection)

    assert any("'users.notes'" in p and "only ids" in p for p in problems)


def test_a_database_object_is_not_needed_to_audit_the_models() -> None:
    assert Database is not None and audit_metadata(Base.metadata) == []


# === the one sealed column of the vault ===============================================


def test_binary_data_is_allowed_in_the_vault_sealed_column_and_nowhere_else() -> None:
    from sqlalchemy import LargeBinary

    assert audit_metadata(metadata_with(Column("sealed", LargeBinary), table="vault_items")) == []
    assert audit_metadata(metadata_with(Column("sealed", LargeBinary), table="crm_outbox")) == []
    assert audit_metadata(metadata_with(Column("body", LargeBinary), table="crm_outbox"))
    assert audit_metadata(metadata_with(Column("sealed", LargeBinary), table="users"))
    assert audit_metadata(metadata_with(Column("blob_data", LargeBinary), table="vault_items"))
    assert audit_metadata(metadata_with(Column("sealed", String(20)), table="vault_items"))
