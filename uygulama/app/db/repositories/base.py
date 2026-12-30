"""The generic repository: standard asynchronous CRUD for one table, and the way it fails.

Everything that talks to the database for a table goes through a repository: the services and the
routes never see a query, a ``select`` or a session. What a repository does and does not do:

* **It persists and retrieves. Nothing else.** No scoring, no LLM call, no business rule, no
  validation of values (the Create and Update schemas are validated when they are built, before a
  repository is called). A rule such as "the month starts on the first" belongs in a service.
* **It never commits.** The caller owns the unit of work: the session of a request (committed when
  the request succeeds) or ``Database.session()``. A repository ``flush``es, so that a violation is
  raised *here*, where it can be handled, and the returned object is fully loaded (safe to read in
  asynchronous code). ``commit()`` ends the unit of work explicitly, with the same error handling.
* **A database failure is a domain error.** Whatever the database or its driver raises, the
  session is rolled back and a :class:`DatabaseOperationError` (or a subtype:
  ``DatabaseIntegrityError`` for a broken rule, ``DatabaseUnavailableError`` for a lost connection)
  is raised. The message is fixed text: SQL, values and the drivers' own messages (which repeat
  the values) never leave the repository, and the log line holds the error type only.

The four type parameters let the type checker follow the data: ``users.get(id)`` is a
``User | None``, ``create`` wants a ``UserCreate`` and returns a ``User``; the wrong schema or key
is a type error.
"""

import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Any, Generic, TypeVar

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base, DatabaseUnavailableError
from app.core.exceptions import DatabaseIntegrityError, DatabaseOperationError

logger = logging.getLogger(__name__)

ModelType = TypeVar("ModelType", bound=Base)
KeyType = TypeVar("KeyType")
CreateSchemaType = TypeVar("CreateSchemaType", bound=BaseModel)
UpdateSchemaType = TypeVar("UpdateSchemaType", bound=BaseModel)
_Result = TypeVar("_Result")

DEFAULT_PAGE_SIZE = 100
MAX_PAGE_SIZE = 500
# Exceptions of these libraries are database failures even though they are not SQLAlchemy's: a
# driver raises its own when it cannot open a connection (a wrong password, a refused connection).
_DRIVER_MODULES = frozenset({"asyncpg", "aiosqlite", "sqlite3"})


def _is_database_failure(error: Exception) -> bool:
    return isinstance(error, SQLAlchemyError | OSError) or (
        type(error).__module__.partition(".")[0] in _DRIVER_MODULES
    )


def _sqlstate(error: object) -> str:
    return str(getattr(error, "sqlstate", None) or "")


def _is_lost_connection(error: Exception) -> bool:
    """The connection is gone or cannot be made (no network, a refused or rejected login)."""
    state = _sqlstate(error) or _sqlstate(getattr(error, "orig", None))
    return (
        isinstance(error, OSError)
        or bool(getattr(error, "connection_invalidated", False))
        or state.startswith(("08", "28"))  # connection exception, invalid authorization
        or state == "57P03"  # the server is starting up or shutting down
    )


class BaseRepository(Generic[ModelType, KeyType, CreateSchemaType, UpdateSchemaType]):
    """Asynchronous CRUD for one model. Subclass it, and add the queries that table needs."""

    def __init__(self, model: type[ModelType], session: AsyncSession) -> None:
        mapper = sa_inspect(model)
        if len(mapper.primary_key) != 1:
            raise TypeError(f"{model.__name__} must have a single-column primary key")
        self._model = model
        self._session = session
        self._primary_key = mapper.primary_key[0]
        self._columns = frozenset(attribute.key for attribute in mapper.column_attrs)

    # --- reading ---------------------------------------------------------------------------

    async def get(self, id: KeyType) -> ModelType | None:
        """The row with this primary key, or ``None``."""

        async def work() -> ModelType | None:
            return await self._session.get(self._model, id)

        return await self._guard("get", work)

    async def get_multi(
        self, *, offset: int = 0, limit: int = DEFAULT_PAGE_SIZE
    ) -> Sequence[ModelType]:
        """A page of rows, in primary-key order.

        Raises:
            ValueError: ``offset`` is negative, or ``limit`` is not between 1 and ``MAX_PAGE_SIZE``.
        """
        self._check_page(offset, limit)

        async def work() -> Sequence[ModelType]:
            statement = select(self._model).order_by(self._primary_key).offset(offset).limit(limit)
            return (await self._session.execute(statement)).scalars().all()

        return await self._guard("get_multi", work)

    async def count(self) -> int:
        """How many rows the table has."""

        async def work() -> int:
            statement = select(func.count()).select_from(self._model)
            return int((await self._session.execute(statement)).scalar_one())

        return await self._guard("count", work)

    # --- writing -----------------------------------------------------------------------------

    async def create(self, data: CreateSchemaType) -> ModelType:
        """Add a row (flushed, not committed) and return it with its defaults filled in."""

        async def work() -> ModelType:
            instance = self._model(**data.model_dump())
            self._session.add(instance)
            await self._session.flush()
            return instance

        return await self._guard("create", work)

    async def update(self, id: KeyType, data: UpdateSchemaType) -> ModelType | None:
        """Change the fields that are set in ``data`` (the others keep their value).

        Returns:
            The updated row, or ``None`` if there is no row with this key.

        Raises:
            ValueError: ``data`` has a field that is not a column of the table.
        """
        values = data.model_dump(exclude_unset=True)
        unknown = values.keys() - self._columns
        if unknown:
            raise ValueError(f"{self._model.__name__} has no column {sorted(unknown)}")

        async def work() -> ModelType | None:
            instance = await self._session.get(self._model, id)
            if instance is None:
                return None
            for name, value in values.items():
                setattr(instance, name, value)
            await self._session.flush()
            return instance

        return await self._guard("update", work)

    async def delete(self, id: KeyType) -> bool:
        """Delete the row (flushed, not committed). ``True`` if there was one."""

        async def work() -> bool:
            instance = await self._session.get(self._model, id)
            if instance is None:
                return False
            await self._session.delete(instance)
            await self._session.flush()
            return True

        return await self._guard("delete", work)

    # --- the unit of work ----------------------------------------------------------------------

    async def commit(self) -> None:
        """Commit the session (the unit of work of every repository that shares it)."""

        async def work() -> None:
            await self._session.commit()

        await self._guard("commit", work)

    async def rollback(self) -> None:
        """Discard what was flushed since the last commit. Never raises."""
        await self._rollback_quietly()

    # --- for the concrete repositories ------------------------------------------------------------

    async def _all(self, statement: Any, operation: str) -> Sequence[ModelType]:
        """Run a ``select`` of this model and return its rows (with the failure handling)."""

        async def work() -> Sequence[ModelType]:
            return (await self._session.execute(statement)).scalars().all()

        return await self._guard(operation, work)

    async def _one_or_none(self, statement: Any, operation: str) -> ModelType | None:
        async def work() -> ModelType | None:
            return (await self._session.execute(statement)).scalars().first()

        return await self._guard(operation, work)

    async def _guard(self, operation: str, work: Callable[[], Awaitable[_Result]]) -> _Result:
        """Run ``work``; turn a database failure into a domain error, after a rollback."""
        try:
            return await work()
        except Exception as error:
            if not _is_database_failure(error):
                raise  # a bug of the caller, or an error that is already a domain error
            await self._rollback_quietly()
            logger.error(
                "database_operation_failed repository=%s operation=%s error_type=%s",
                type(self).__name__,
                operation,
                type(error).__name__,
            )
            message = f"The database operation failed ({operation})"
            if isinstance(error, IntegrityError):
                raise DatabaseIntegrityError(
                    f"The change conflicts with the data that exists ({operation})"
                ) from None
            if _is_lost_connection(error):
                raise DatabaseUnavailableError(
                    f"The database is unavailable ({operation})"
                ) from None
            raise DatabaseOperationError(message) from None

    async def _rollback_quietly(self) -> None:
        try:
            await self._session.rollback()
        except Exception as error:  # a dead connection cannot be rolled back; the error stands
            logger.warning(
                "database_rollback_failed repository=%s error_type=%s",
                type(self).__name__,
                type(error).__name__,
            )

    @staticmethod
    def _check_page(offset: int, limit: int) -> None:
        if offset < 0:
            raise ValueError("offset must not be negative")
        if not 1 <= limit <= MAX_PAGE_SIZE:
            raise ValueError(f"limit must be between 1 and {MAX_PAGE_SIZE}")
