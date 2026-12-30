"""Helpers for the erasure tests: accounts that own API keys and usage logs, and a way to count."""

import asyncio
import sqlite3
import uuid
from pathlib import Path

from app.core.config import Settings
from app.core.database import Database
from app.db.repositories import ApiKeyRepository, UsageLogRepository
from app.schemas.accounts import ApiKeyCreate, UsageLogCreate
from tests.db_helpers import key_hash

TABLES = ("users", "api_keys", "usage_logs")


def give_data(settings: Settings, user_id: uuid.UUID, *, logs: int = 3, secret: str) -> None:
    """One API key and ``logs`` usage logs (the first made with the key) for an account."""

    async def run() -> None:
        database = Database(settings)
        try:
            async with database.session() as session:
                keys, usage = ApiKeyRepository(session), UsageLogRepository(session)
                key = await keys.create(
                    ApiKeyCreate(user_id=user_id, key_prefix=secret[:8], key_hash=key_hash(secret))
                )
                for number in range(logs):
                    await usage.create(
                        UsageLogCreate(
                            user_id=user_id,
                            api_key_id=key.id if number == 0 else None,
                            operation="cv_parse",
                            input_tokens=10 + number,
                        )
                    )
        finally:
            await database.dispose()

    asyncio.run(run())


def count_rows(folder: Path, user_id: uuid.UUID | None = None) -> dict[str, int]:
    """Rows per table, counted by a separate connection to the file (what is really on disk)."""
    connection = sqlite3.connect(folder / "app.db")
    try:
        counts: dict[str, int] = {}
        for table in TABLES:
            column = "id" if table == "users" else "user_id"
            query = f"SELECT COUNT(*) FROM {table}"  # noqa: S608
            args: tuple[str, ...] = ()
            if user_id is not None:
                query += f" WHERE {column} = ?"
                args = (user_id.hex,)
            counts[table] = int(connection.execute(query, args).fetchone()[0])
        return counts
    finally:
        connection.close()
