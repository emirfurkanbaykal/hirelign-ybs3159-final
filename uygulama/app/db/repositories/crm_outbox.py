"""The CRM outbox: events waiting to be sent, one sealed body each (F5).

The repository stores and finds rows. It never opens a body (it has no key), never reads a clock
(the caller says what "now" is) and never commits on its own (``commit`` ends the unit of work).
"""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any, cast

from pydantic import BaseModel
from sqlalchemy import CursorResult, delete, exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models import CrmOutbox
from app.db.repositories.base import BaseRepository


class CrmOutboxRepository(BaseRepository[CrmOutbox, int, BaseModel, BaseModel]):
    """Add, find, retry and remove the outbox rows."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(CrmOutbox, session)

    async def add(
        self,
        *,
        event_id: str,
        user_id: uuid.UUID,
        action: str,
        sealed: bytes,
        occurred_at: datetime,
        next_attempt_at: datetime,
    ) -> int:
        """Add a row (flushed, not committed) and return its id."""

        async def work() -> int:
            row = CrmOutbox(
                event_id=event_id,
                user_id=user_id,
                action=action,
                sealed=sealed,
                occurred_at=occurred_at,
                next_attempt_at=next_attempt_at,
                attempts=0,
            )
            self._session.add(row)
            await self._session.flush()
            return row.id

        return await self._guard("add", work)

    async def due(self, now: datetime, limit: int) -> Sequence[CrmOutbox]:
        """The rows to try now (``next_attempt_at <= now``), oldest id first.

        A person's rows keep their order: while an older row of the same person waits for a later
        time, the newer rows do not come up either.
        """
        older = aliased(CrmOutbox)
        held_back = exists().where(
            older.user_id == CrmOutbox.user_id,
            older.id < CrmOutbox.id,
            older.next_attempt_at > now,
        )
        statement = (
            select(CrmOutbox)
            .where(CrmOutbox.next_attempt_at <= now, ~held_back)
            .order_by(CrmOutbox.id)
            .limit(limit)
        )
        return await self._all(statement, "due")

    async def delete(self, row_id: int) -> bool:
        """Remove the row (flushed, not committed). ``True`` if there was one."""

        async def work() -> bool:
            result = cast(
                "CursorResult[Any]",
                await self._session.execute(delete(CrmOutbox).where(CrmOutbox.id == row_id)),
            )
            return result.rowcount > 0

        return await self._guard("delete", work)

    async def retry_later(
        self, row_id: int, *, attempts: int, next_attempt_at: datetime, last_error: str | None
    ) -> bool:
        """Note a failed try (flushed, not committed): the count, the next time, a short code."""

        async def work() -> bool:
            result = cast(
                "CursorResult[Any]",
                await self._session.execute(
                    update(CrmOutbox)
                    .where(CrmOutbox.id == row_id)
                    .values(
                        attempts=attempts,
                        next_attempt_at=next_attempt_at,
                        last_error=last_error,
                    )
                ),
            )
            return result.rowcount > 0

        return await self._guard("retry_later", work)

    async def forget_user(self, user_id: uuid.UUID) -> int:
        """Remove the waiting rows of this account except ``erase`` (flushed); how many."""

        async def work() -> int:
            result = cast(
                "CursorResult[Any]",
                await self._session.execute(
                    delete(CrmOutbox).where(
                        CrmOutbox.user_id == user_id, CrmOutbox.action != "erase"
                    )
                ),
            )
            return int(result.rowcount)

        return await self._guard("forget_user", work)

    async def rows_of(self, user_id: uuid.UUID) -> Sequence[CrmOutbox]:
        """The waiting rows of this account, oldest first."""
        return await self._all(
            select(CrmOutbox).where(CrmOutbox.user_id == user_id).order_by(CrmOutbox.id),
            "rows_of",
        )

    async def pending_for(self, user_id: uuid.UUID) -> int:
        """How many rows of this account are waiting."""

        async def work() -> int:
            statement = select(func.count()).select_from(CrmOutbox).where(
                CrmOutbox.user_id == user_id
            )
            return int((await self._session.execute(statement)).scalar_one())

        return await self._guard("pending_for", work)
