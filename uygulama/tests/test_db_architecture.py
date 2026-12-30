"""The database layer is asynchronous all the way, and has one place for its tables."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYNC_DRIVERS = {"sqlite3", "psycopg2", "psycopg", "pymysql", "mysql", "pg8000", "cx_Oracle"}
DRIVERS_USED_BY_NAME_ONLY = {
    "asyncpg",
    "aiosqlite",
}  # SQLAlchemy loads them; code never imports them
SYNC_SQLALCHEMY = {"create_engine", "Session", "sessionmaker", "scoped_session"}


def python_files(*folders: str) -> list[Path]:
    return [path for folder in folders for path in (ROOT / folder).rglob("*.py")]


def imports(path: Path) -> list[tuple[str, str | None]]:
    """``(module, name)`` of every import: ``from a import b`` is ``("a", "b")``."""
    found: list[tuple[str, str | None]] = []
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            found += [(alias.name, None) for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found += [(node.module, alias.name) for alias in node.names]
    return found


def test_no_synchronous_database_driver_is_imported_anywhere() -> None:
    for path in python_files("app", "migrations", "scripts"):
        used = {module.split(".")[0] for module, _ in imports(path)}
        assert not used & SYNC_DRIVERS, path.name


def test_the_async_drivers_are_chosen_by_the_url_never_imported_by_the_code() -> None:
    for path in python_files("app", "migrations"):
        used = {module.split(".")[0] for module, _ in imports(path)}
        assert not used & DRIVERS_USED_BY_NAME_ONLY, path.name


def test_no_synchronous_engine_or_session_is_used_in_the_application() -> None:
    for path in python_files("app", "migrations"):
        for module, name in imports(path):
            if (
                module == "sqlalchemy"
                or module == "sqlalchemy.orm"
                or module == "sqlalchemy.engine"
            ):
                assert name not in SYNC_SQLALCHEMY, f"{path.name}: {module}.{name}"


def test_the_only_engine_factory_is_the_asynchronous_one() -> None:
    for path in python_files("app", "migrations"):
        source = path.read_text("utf-8")
        if path.name != "database.py":
            assert "create_async_engine" not in source, path.name
    assert "create_async_engine" in (ROOT / "app" / "core" / "database.py").read_text("utf-8")


def test_the_tables_are_defined_in_one_place_and_only_there() -> None:
    owners = [
        path.relative_to(ROOT).as_posix()
        for path in python_files("app")
        if "__tablename__" in path.read_text("utf-8")
    ]

    assert owners == ["app/db/models.py"]


def test_the_models_cannot_see_a_candidates_data_types() -> None:
    """No import of the CV, job, scoring or letter schemas or services: nothing to store them in."""
    for module, _ in imports(ROOT / "app" / "db" / "models.py"):
        assert not module.startswith(("app.schemas", "app.services")), module
    for module, _ in imports(ROOT / "app" / "core" / "database.py"):
        assert not module.startswith(("app.schemas", "app.services")), module


def test_the_database_libraries_are_pinned() -> None:
    requirements = (ROOT / "requirements.txt").read_text("utf-8").lower().splitlines()
    pinned = {line.split("==")[0].split("[")[0] for line in requirements if "==" in line}

    assert {"sqlalchemy", "alembic", "aiosqlite", "asyncpg"} <= pinned
    assert any(line.startswith("sqlalchemy[asyncio]==") for line in requirements)
