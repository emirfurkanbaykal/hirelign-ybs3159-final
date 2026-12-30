"""FastAPI dependencies of the data layer: the database, one session per request, the repositories.

All the repositories of a request share **one** session (FastAPI resolves ``get_session`` once per
request), so they form one unit of work: committed when the request succeeds, rolled back when it
fails. This is the only place where a route's dependencies meet SQLAlchemy: the API layer imports
the providers below and never the library.
"""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Database, DatabaseUnavailableError
from app.db.repositories import (
    ApiKeyRepository,
    CrmOutboxRepository,
    UsageLogRepository,
    UserRepository,
    VaultRepository,
)


def get_database(request: Request) -> Database:
    """The application's database (created at startup, see ``app.main``)."""
    database = getattr(request.app.state, "database", None)
    if not isinstance(database, Database):
        raise DatabaseUnavailableError("The database is not available")
    return database


async def get_session(
    database: Annotated[Database, Depends(get_database)],
) -> AsyncIterator[AsyncSession]:
    """A session for one request: committed if the request succeeds, rolled back if it fails."""
    async with database.session() as session:
        yield session


Session = Annotated[AsyncSession, Depends(get_session)]


def get_user_repository(session: Session) -> UserRepository:
    return UserRepository(session)


def get_api_key_repository(session: Session) -> ApiKeyRepository:
    return ApiKeyRepository(session)


def get_usage_log_repository(session: Session) -> UsageLogRepository:
    return UsageLogRepository(session)


def get_vault_repository(session: Session) -> VaultRepository:
    return VaultRepository(session)


def get_crm_outbox_repository(session: Session) -> CrmOutboxRepository:
    return CrmOutboxRepository(session)
