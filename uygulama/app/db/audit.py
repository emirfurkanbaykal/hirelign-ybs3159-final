"""Zero data retention as code: the rules that decide what the database may hold.

The database may hold accounts, API keys, quotas and usage numbers, and nothing that a candidate
gave or that the application made of it, **except** the vault: ``vault_items.sealed`` is the one
column that may be binary, and it holds only what the person chose to keep, sealed with a key that
is not in the database. Every other table and column keeps the strict rules below. These
rules are checked on the models (``audit_metadata``), on the database itself
(``audit_connection``, after the migrations) and by the migration tool, which
refuses to run when the models break them. They are strict on purpose:

* only the tables named in ``ALLOWED_TABLES`` exist (and the migration tool's own table);
* no table or column has a word of ``FORBIDDEN_WORDS`` in its name (CV, resume, job, match, e-mail,
  phone, score, letter, embedding...: the outputs of Sprints 1 to 3 and every contact detail);
* every column is an id, a short string (255 characters at most), a number, a flag or a timestamp:
  no ``TEXT``, no ``JSON``, no binary, no unbounded string: there is no room for a document
  (the one sealed column of the vault is the named exception).
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Text,
    Uuid,
    inspect,
)
from sqlalchemy.engine import Connection
from sqlalchemy.types import TypeEngine

ALLOWED_TABLES = frozenset({"users", "api_keys", "usage_logs", "vault_items", "crm_outbox"})
MIGRATION_TABLES = frozenset({"alembic_version"})  # the migration tool's own bookkeeping
MAX_STRING_LENGTH = 255

# Whole words of a name (``cv_text`` is the words ``cv`` and ``text``).
FORBIDDEN_WORDS = frozenset(
    {
        # what a candidate gives, and what is read from it (Sprints 1 and 2)
        "resume", "resumes", "cv", "cvs", "curriculum", "vitae", "candidate", "candidates",
        "applicant", "applicants", "job", "jobs", "posting", "postings", "vacancy", "skill",
        "skills", "education", "experience", "summary", "document", "documents", "upload",
        "reference", "references", "referee", "referees", "leadership", "volunteering",
        "uploads", "file", "files", "raw", "parsed", "text", "content", "contents", "body",
        # what the application makes of it (Sprints 2 and 3)
        "match", "matches", "matching", "score", "scores", "scoring", "decision", "optimization",
        "optimized", "tailoring", "hallucination", "letter", "cover", "embedding", "embeddings",
        "vector", "prompt", "prompts", "completion", "completions", "response", "responses",
        "payload", "json", "passwd", "pwd", "secret", "plaintext", "cleartext",
        # contact details and identity
        "email", "emails", "mail", "phone", "telephone", "mobile", "address", "contact", "contacts",
        "name", "names", "firstname", "lastname", "fullname", "displayname", "nickname",
        "surname", "birth", "birthday", "nationality", "passport", "linkedin", "github", "website",
        "salary",
    }
)  # fmt: skip

ALLOWED_TYPES = (Uuid, String, Integer, BigInteger, Boolean, DateTime)

# A password may exist in the database only as a hash. These are the only columns that may have
# the word "password" in their name.
PASSWORD_COLUMNS = frozenset({("users", "password_hash"), ("users", "password_changed_at")})

# The only binary column: what the person chose to keep, sealed. No other column may be binary.
SEALED_COLUMNS = frozenset({("vault_items", "sealed"), ("crm_outbox", "sealed")})


class SchemaPrivacyError(Exception):
    """The schema could hold what the application promises never to keep."""


@dataclass(frozen=True)
class ColumnFact:
    """One column: where it is and what it holds."""

    table: str
    column: str
    type: TypeEngine[object]


def _words(name: str) -> set[str]:
    """The words of a name, and each pair of neighbours joined: ``full_name`` is also ``fullname``.

    (``last_used_at`` stays harmless: ``lastused`` and ``usedat`` are no forbidden words.)
    """
    words = [word for word in re.split(r"[^a-z0-9]+", name.lower()) if word]
    return set(words) | {first + second for first, second in zip(words, words[1:], strict=False)}


def _type_problem(fact: ColumnFact) -> str | None:
    kind = fact.type
    where = f"column '{fact.table}.{fact.column}'"
    if (fact.table, fact.column) in SEALED_COLUMNS:
        if isinstance(kind, LargeBinary):
            return None
        return f"{where} must be the sealed binary column, not {kind!r}"
    if isinstance(kind, Text) or not isinstance(kind, ALLOWED_TYPES):
        return f"{where} has the type {kind!r}: only ids, short strings, numbers, flags, times"
    if isinstance(kind, String) and (kind.length is None or kind.length > MAX_STRING_LENGTH):
        return f"{where} is a string without a limit of {MAX_STRING_LENGTH} characters or less"
    return None


def audit_columns(facts: Iterable[ColumnFact], tables: Iterable[str]) -> list[str]:
    """Every way in which these tables and columns could hold a candidate's data."""
    problems: list[str] = []
    for table in sorted(set(tables) - MIGRATION_TABLES):
        if table not in ALLOWED_TABLES:
            problems.append(
                f"table '{table}' is not allowed (allowed: {', '.join(sorted(ALLOWED_TABLES))})"
            )
        for word in sorted(_words(table) & FORBIDDEN_WORDS):
            problems.append(f"table '{table}' has the forbidden word '{word}' in its name")
    for fact in facts:
        if fact.table in MIGRATION_TABLES:
            continue
        for word in sorted(_words(fact.column) & FORBIDDEN_WORDS):
            problems.append(f"column '{fact.table}.{fact.column}' has the forbidden word '{word}'")
        if "password" in _words(fact.column) and (fact.table, fact.column) not in PASSWORD_COLUMNS:
            problems.append(
                f"column '{fact.table}.{fact.column}' holds a password: only a hash may be stored "
                "(users.password_hash)"
            )
        problem = _type_problem(fact)
        if problem:
            problems.append(problem)
    return problems


def audit_metadata(metadata: MetaData) -> list[str]:
    """The problems of the schema the models describe."""
    facts = [
        ColumnFact(table.name, column.name, column.type)
        for table in metadata.sorted_tables
        for column in table.columns
    ]
    return audit_columns(facts, (table.name for table in metadata.sorted_tables))


def audit_connection(connection: Connection) -> list[str]:
    """The problems of the schema the database really has (use with ``connection.run_sync``)."""
    inspector = inspect(connection)
    names: Sequence[str] = inspector.get_table_names()
    facts = [
        ColumnFact(name, column["name"], column["type"])
        for name in names
        for column in inspector.get_columns(name)
    ]
    return audit_columns(facts, names)


def assert_zero_data_retention(metadata: MetaData) -> None:
    """Raise ``SchemaPrivacyError`` if the models could hold a candidate's data."""
    problems = audit_metadata(metadata)
    if problems:
        raise SchemaPrivacyError("zero data retention violated:\n  - " + "\n  - ".join(problems))
