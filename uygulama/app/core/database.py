"""The asynchronous database: engine, session factory and session context manager.

Everything here is non-blocking (SQLAlchemy 2.0 ``asyncio`` with ``asyncpg`` or ``aiosqlite``): a
database call never holds up the FastAPI event loop. A synchronous driver cannot be configured
(see :mod:`app.core.config`).

Privacy of the connection:

* The URL is a secret. It is read from ``DATABASE_URL`` (a ``SecretStr``), handed to SQLAlchemy and
  never kept anywhere else: it appears in no log line, no ``repr`` and no error message. Log lines
  and :meth:`Database.describe` name the dialect and the driver only.
* ``hide_parameters=True`` keeps the values of a statement out of the errors SQLAlchemy raises, and
  ``echo`` is off: a statement log would hold the values too.

What may be stored here is decided in :mod:`app.db.models` (and enforced by :mod:`app.db.audit`):
accounts, API keys, quotas and usage numbers, never anything of a candidate's CV.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import MetaData, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import DatabaseSettings
from app.core.exceptions import DatabaseOperationError

logger = logging.getLogger(__name__)

# Names every constraint, so that a migration can drop or change it by name on any database.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """The base of every table: one metadata registry, which the migrations read."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    # A row is read back with the values the database filled in (``created_at``, ``updated_at``)
    # as part of the INSERT/UPDATE itself, on every database. Without it those attributes are
    # expired, and reading one in asynchronous code fails: it would need a second, lazy query.
    __mapper_args__ = {"eager_defaults": True}


class DatabaseUnavailableError(DatabaseOperationError):
    """The database cannot be reached (the message never holds the connection URL)."""

    code = "database_unavailable"
    http_status = 503


def _is_memory_sqlite(database: str | None) -> bool:
    return database in (None, "", ":memory:") or bool(
        database and database.startswith("file::memory:")
    )


def create_engine(settings: DatabaseSettings, *, for_migrations: bool = False) -> AsyncEngine:
    """The asynchronous engine for ``settings`` (nothing connects until it is used).

    ``for_migrations`` opens a connection per use and keeps none (a migration is a short, single
    job: no pool to keep alive).

    Raises:
        DatabaseUnavailableError: The folder of a SQLite file cannot be created.
    """
    url = make_url(settings.database_url.get_secret_value())
    options: dict[str, Any] = {"echo": False, "hide_parameters": True}
    if url.get_backend_name() == "sqlite":
        # (An in-memory database needs nothing here: SQLAlchemy gives it one shared connection,
        # a ``StaticPool``, because every new connection to ":memory:" is a new, empty database.)
        if not _is_memory_sqlite(url.database):
            try:
                Path(str(url.database)).parent.mkdir(parents=True, exist_ok=True)
            except OSError:  # the message of an OSError holds the path
                raise DatabaseUnavailableError("The database folder could not be created") from None
            if for_migrations:
                options["poolclass"] = NullPool
    elif for_migrations:
        options["poolclass"] = NullPool
    else:
        options |= {
            "pool_size": settings.db_pool_size,
            "max_overflow": settings.db_max_overflow,
            "pool_timeout": settings.db_pool_timeout_seconds,
            "pool_recycle": settings.db_pool_recycle_seconds,
            "pool_pre_ping": True,  # a connection the server closed is replaced, not handed out
        }
    engine = create_async_engine(url, **options)
    # A migration must not enforce foreign keys on SQLite: it rebuilds a table to change it (SQLite
    # cannot add a constraint any other way), and dropping the old table would, with foreign keys
    # on, cascade-delete every row that belongs to it.
    if url.get_backend_name() == "sqlite" and not for_migrations:

        @event.listens_for(engine.sync_engine, "connect")
        def _enforce_foreign_keys(connection: Any, _record: Any) -> None:
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")  # SQLite ignores foreign keys unless asked
            # A deleted row is overwritten with zeros, not just unlinked: without this the bytes of
            # an erased account (card S5-6) stay readable in the file until something reuses them.
            cursor.execute("PRAGMA secure_delete=ON")
            cursor.close()

    return engine


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Sessions that keep their objects usable after a commit (no hidden reload per attribute)."""
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Database:
    """The engine and the sessions of the application: build once, share, dispose at shutdown."""

    def __init__(self, settings: DatabaseSettings) -> None:
        self._engine = create_engine(settings)
        self._factory = create_session_factory(self._engine)

    @property
    def engine(self) -> AsyncEngine:
        return self._engine

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        return self._factory

    def describe(self) -> str:
        """``postgresql+asyncpg``: all that may be shown or logged about the connection."""
        return f"{self._engine.dialect.name}+{self._engine.dialect.driver}"

    def __repr__(self) -> str:
        return f"Database({self.describe()})"

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """A session for one unit of work: committed if the block ends, rolled back if it raises.

        The session is always closed, which gives its connection back to the pool.
        """
        async with self._factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    async def check(self) -> None:
        """Connect and run ``SELECT 1``.

        Raises:
            DatabaseUnavailableError: The database cannot be reached or refuses the credentials.
        """
        try:
            async with self._engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception as error:  # noqa: BLE001  (any failure to connect means "unavailable")
            # The drivers raise their own exceptions at connection time (a wrong password is
            # ``asyncpg``'s, not SQLAlchemy's): all of them are caught, none is shown, because
            # their messages carry the user name or the address.
            logger.error(
                "database_unavailable database=%s error_type=%s",
                self.describe(),
                type(error).__name__,
            )
            raise DatabaseUnavailableError("The database could not be reached") from None

    async def dispose(self) -> None:
        """Close every pooled connection (at shutdown)."""
        await self._engine.dispose()
