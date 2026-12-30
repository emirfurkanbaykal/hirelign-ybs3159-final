"""Helpers for the database tests: a fresh in-memory database, and ways to make accounts."""

import hashlib
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from pydantic import SecretStr

from app.core.config import DatabaseSettings
from app.core.database import Base, Database
from app.db.models import ApiKey, UsageLog, User


def memory_settings() -> DatabaseSettings:
    return DatabaseSettings(_env_file=None, database_url=SecretStr("sqlite+aiosqlite:///:memory:"))


@asynccontextmanager
async def fresh_database() -> AsyncIterator[Database]:
    """An empty in-memory database with every table of the models."""
    database = Database(memory_settings())
    async with database.engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    try:
        yield database
    finally:
        await database.dispose()


def key_hash(secret: str = "sk-test-key") -> str:
    """What is stored of an API key: the SHA-256 of it, never the key."""
    return hashlib.sha256(secret.encode()).hexdigest()


def make_user(**changes: object) -> User:
    return User(id=uuid.uuid4(), **changes)


def make_key(user: User, secret: str = "sk-test-key", **changes: object) -> ApiKey:
    return ApiKey(
        id=uuid.uuid4(),
        user_id=user.id,
        key_prefix=secret[:8],
        key_hash=key_hash(secret),
        **changes,
    )


def make_usage(user: User, **changes: object) -> UsageLog:
    values: dict[str, object] = {"user_id": user.id, "operation": "cv_parse"}
    return UsageLog(**(values | changes))


@asynccontextmanager
async def fresh_file_database(folder: Path) -> AsyncIterator[Database]:
    """An empty SQLite file database (separate connections: uncommitted work is not shared)."""
    url = SecretStr(f"sqlite+aiosqlite:///{folder / 'repo.db'}")
    database = Database(DatabaseSettings(_env_file=None, database_url=url))
    async with database.engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    try:
        yield database
    finally:
        await database.dispose()


def at(
    year: int, month: int, day: int, hour: int = 0, minute: int = 0, second: int = 0
) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)


def usage_row(
    user: User, when: datetime, *, input_tokens: int = 0, output_tokens: int = 0
) -> UsageLog:
    """A usage row with a chosen time (the schemas cannot set it: the database does)."""
    return UsageLog(
        user_id=user.id,
        operation="cv_parse",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        created_at=when,
    )
