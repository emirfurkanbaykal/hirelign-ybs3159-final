"""Separation of concerns: all data access goes through the repositories, and only through them.

* Services and routes never import SQLAlchemy, a session, a model or a query, and contain no SQL.
* The repositories hold no business logic: they import nothing of the services, the scoring, the
  LLM or the settings, and no validation (that is the schemas').
* The services that handle a candidate's CV do not touch the database at all (zero data retention).
"""

import ast
import re
from pathlib import Path

import pytest

from app.core.database import Base
from app.db.audit import FORBIDDEN_WORDS, _words
from app.schemas import accounts

ROOT = Path(__file__).resolve().parent.parent
# The shape of a statement, not a word: the HTTP header "Pragma" is not SQL.
SQL = re.compile(
    r"^\s*(SELECT\s.+\sFROM\s|INSERT\s+INTO\s|UPDATE\s+\w+\s+SET\s|DELETE\s+FROM\s"
    r"|(CREATE|DROP|ALTER)\s+(TABLE|INDEX)\s|PRAGMA\s+\w+)",
    re.IGNORECASE | re.DOTALL,
)
# The services that may ask a repository for data. Every other service handles a candidate's CV
# (or the products made of it) and never touches the database (zero data retention).
SERVICES_WITH_DATA = (
    "services/usage",
    "services/auth",
    "services/accounts",
    "services/retention",
    "services/vault",
    "services/alerts",
    "services/identity",
    "services/crm",
)


def python_files(folder: str) -> list[Path]:
    return sorted((ROOT / folder).rglob("*.py"))


def imported(path: Path) -> list[str]:
    """Every module a file imports, with the imported name: ``from a import b`` is ``a.b``."""
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names += [node.module, *(f"{node.module}.{alias.name}" for alias in node.names)]
    return names


def string_constants(path: Path) -> list[str]:
    tree = ast.parse(path.read_text("utf-8"))
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    ]


# === services and routes: no SQLAlchemy, no model, no SQL =============================


@pytest.mark.parametrize("folder", ["app/services", "app/api"])
def test_services_and_routes_import_no_sqlalchemy(folder: str) -> None:
    for path in python_files(folder):
        assert not [n for n in imported(path) if n.split(".")[0] == "sqlalchemy"], path.as_posix()


@pytest.mark.parametrize("folder", ["app/services", "app/api"])
def test_services_and_routes_contain_no_sql(folder: str) -> None:
    for path in python_files(folder):
        assert not [s for s in string_constants(path) if SQL.match(s)], path.as_posix()


@pytest.mark.parametrize("folder", ["app/services", "app/api"])
def test_services_and_routes_never_see_a_database_model_or_a_session_type(folder: str) -> None:
    for path in python_files(folder):
        names = imported(path)
        assert not [
            n for n in names if n.startswith(("app.db.models", "app.db.audit"))
        ], path.as_posix()
        assert "app.core.database.Base" not in names and "AsyncSession" not in "".join(
            names
        ), path.as_posix()


def test_routes_do_not_even_import_the_repositories() -> None:
    """A route asks for a service (``Depends``): which repositories it uses is not its business."""
    for path in python_files("app/api/routes"):
        assert not [
            n for n in imported(path) if n.startswith(("app.db.repositories", "app.db.models"))
        ], path.name


def test_the_api_layer_gets_its_providers_from_the_data_layer_not_from_the_library() -> None:
    names = imported(ROOT / "app" / "api" / "dependencies.py")

    assert "app.db.dependencies" in names and not [n for n in names if n.startswith("sqlalchemy")]


def test_the_usage_service_reaches_the_database_only_through_the_repositories() -> None:
    allowed = {
        "app.db.repositories",
        "app.db.repositories.UsageLogRepository",
        "app.db.repositories.UserRepository",
    }
    for path in python_files("app/services/usage"):
        touched = {n for n in imported(path) if n.startswith(("app.db", "app.core.database"))}
        assert touched <= allowed, (path.name, touched - allowed)
    assert any(
        "app.db.repositories" in imported(path) for path in python_files("app/services/usage")
    )


def test_the_services_that_handle_a_candidates_cv_never_touch_the_database() -> None:
    """Zero data retention: only the usage and auth services may see a repository."""
    for path in python_files("app/services"):
        if any(folder in path.as_posix() for folder in SERVICES_WITH_DATA):
            continue
        touched = [
            n for n in imported(path) if n.startswith(("app.db", "app.core.database", "sqlalchemy"))
        ]
        assert not touched, f"{path.as_posix()}: {touched}"


# === the repositories: data, and nothing else =========================================

ALLOWED_IN_REPOSITORIES = (
    "app.core.database",
    "app.core.exceptions",
    "app.db.models",
    "app.db.repositories",
    "app.schemas.accounts",
)
FORBIDDEN_IN_REPOSITORIES = (
    "app.services",
    "app.api",
    "app.core.config",
    "app.core.llm",
    "app.core.scoring",
    "app.core.decision",
    "app.core.matching",
    "app.core.optimization",
    "openai",
    "numpy",
    "tenacity",
    "httpx",
)


def test_a_repository_imports_nothing_of_the_business_logic() -> None:
    for path in python_files("app/db/repositories"):
        for name in imported(path):
            if name.startswith("app."):
                assert name.startswith(ALLOWED_IN_REPOSITORIES), f"{path.name}: {name}"
            assert not name.startswith(FORBIDDEN_IN_REPOSITORIES), f"{path.name}: {name}"


def test_a_repository_holds_no_validation_that_is_the_schemas_job() -> None:
    for path in python_files("app/db/repositories"):
        names = imported(path)
        assert not [
            n
            for n in names
            if n.endswith(("field_validator", "model_validator", "ValidationError"))
        ], path.name


def test_a_repository_makes_no_decision_about_time_or_money() -> None:
    """No clock, no threshold: 'the month' and 'the quota' are rules, and rules are a service's."""
    for path in python_files("app/db/repositories"):
        source = path.read_text("utf-8")
        assert (
            "datetime.now" not in source
            and "utcnow" not in source
            and "monthly_token_quota" not in source
        ), path.name


def test_a_repository_never_commits_on_its_own_except_when_asked_to() -> None:
    """``commit`` appears once: in the method that is called ``commit``."""
    for path in python_files("app/db/repositories"):
        tree = ast.parse(path.read_text("utf-8"))
        for function in (
            n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef | ast.FunctionDef)
        ):
            calls = [
                n for n in ast.walk(function) if isinstance(n, ast.Attribute) and n.attr == "commit"
            ]
            if calls:
                assert function.name == "work" or function.name == "commit", (
                    path.name,
                    function.name,
                )
    source = (ROOT / "app" / "db" / "repositories" / "base.py").read_text("utf-8")
    assert source.count("session.commit()") == 1


# === the schemas and the tables line up ===============================================


def test_the_create_and_update_schemas_can_only_name_columns_that_exist_and_are_not_forbidden() -> (
    None
):
    columns = {
        "UserCreate": "users", "UserUpdate": "users", "ApiKeyCreate": "api_keys",
        "ApiKeyUpdate": "api_keys", "UsageLogCreate": "usage_logs", "NoUpdate": "usage_logs",
    }  # fmt: skip
    for schema, table in columns.items():
        fields = set(getattr(accounts, schema).model_fields)
        assert fields <= {column.name for column in Base.metadata.tables[table].columns}, schema
        assert not {word for field in fields for word in _words(field)} & FORBIDDEN_WORDS, schema


def test_the_read_schemas_expose_only_what_the_tables_hold() -> None:
    for schema, table in (
        ("UserRead", "users"),
        ("ApiKeyRead", "api_keys"),
        ("UsageLogRead", "usage_logs"),
    ):
        fields = set(getattr(accounts, schema).model_fields)
        assert fields <= {column.name for column in Base.metadata.tables[table].columns}, schema
    assert "key_hash" not in accounts.ApiKeyRead.model_fields  # a hash is never handed back
