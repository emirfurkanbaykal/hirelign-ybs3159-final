"""Is the database at the latest migration? (Applying migrations is the job of ``alembic``.)

The application never changes the schema on its own at startup: with several instances starting
at once that is a race, and a migration is a deliberate step of a deployment (``alembic upgrade
head``).
It only *looks*, so that a forgotten migration is reported (the readiness check, a log line) and
not discovered by the first request that needs a missing table.
"""

from pathlib import Path
from typing import Literal

from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

from app.core.database import Database

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent.parent / "migrations"
VERSION_TABLE = "alembic_version"

SchemaStatus = Literal["current", "outdated", "unmigrated"]


def head_revision(directory: Path = MIGRATIONS_DIR) -> str | None:
    """The newest migration there is (``None`` if there is none)."""
    return ScriptDirectory(str(directory)).get_current_head()


async def current_revision(database: Database) -> str | None:
    """The migration the database is at (``None`` if no migration was ever applied)."""
    async with database.engine.connect() as connection:
        if not await connection.run_sync(lambda sync: inspect(sync).has_table(VERSION_TABLE)):
            return None
        result = await connection.execute(text(f"SELECT version_num FROM {VERSION_TABLE}"))
        row = result.first()
        return None if row is None else str(row[0])


async def schema_status(database: Database, directory: Path = MIGRATIONS_DIR) -> SchemaStatus:
    """``current``, ``outdated`` (a migration is missing) or ``unmigrated`` (none applied)."""
    applied = await current_revision(database)
    if applied is None:
        return "unmigrated"
    return "current" if applied == head_revision(directory) else "outdated"
