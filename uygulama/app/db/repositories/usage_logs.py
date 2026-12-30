"""Usage logs: what each operation cost. Append-only."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DatabaseOperationError
from app.db.models import UsageLog
from app.db.repositories.base import DEFAULT_PAGE_SIZE, BaseRepository
from app.schemas.accounts import NoUpdate, UsageLogCreate


@dataclass(frozen=True)
class TokenTotals:
    """Sums over a set of usage logs."""

    input_tokens: int
    output_tokens: int
    calls: int


class UsageLogRepository(BaseRepository[UsageLog, int, UsageLogCreate, NoUpdate]):
    """Write usage logs and add them up. A log is never changed after it is written."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(UsageLog, session)

    async def update(self, id: int, data: NoUpdate) -> UsageLog | None:
        """Not supported: a usage log is a record of what happened, and is not edited."""
        raise DatabaseOperationError("Usage logs are append-only and cannot be updated")

    async def list_for_user(
        self, user_id: uuid.UUID, *, offset: int = 0, limit: int = DEFAULT_PAGE_SIZE
    ) -> Sequence[UsageLog]:
        """The logs of an account, newest first."""
        self._check_page(offset, limit)
        statement = (
            select(UsageLog)
            .where(UsageLog.user_id == user_id)
            .order_by(UsageLog.created_at.desc(), UsageLog.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return await self._all(statement, "list_for_user")

    async def sum_tokens(
        self, user_id: uuid.UUID, *, since: datetime, until: datetime
    ) -> TokenTotals:
        """Tokens and calls of an account from ``since`` (included) to ``until`` (excluded)."""

        async def work() -> TokenTotals:
            statement = select(
                func.coalesce(func.sum(UsageLog.input_tokens), 0),
                func.coalesce(func.sum(UsageLog.output_tokens), 0),
                func.count(),
            ).where(
                UsageLog.user_id == user_id,
                UsageLog.created_at >= since,
                UsageLog.created_at < until,
            )
            input_tokens, output_tokens, calls = (await self._session.execute(statement)).one()
            return TokenTotals(int(input_tokens), int(output_tokens), int(calls))

        return await self._guard("sum_tokens", work)

    async def purge_old_logs(self, cutoff: datetime, *, limit: int | None = None) -> int:
        """Permanently delete the logs written before ``cutoff`` (flushed, not committed).

        ``limit`` caps how many go in one call (the oldest first), so that a job can delete a
        large backlog in short transactions. An empty result is not an error: it returns 0.

        Returns:
            How many logs were deleted.

        Raises:
            ValueError: ``cutoff`` has no time zone (a moment must be unambiguous), or ``limit``
                is less than 1.
        """
        moment = self._utc(cutoff)
        if limit is not None and limit < 1:
            raise ValueError("limit must be at least 1")

        async def work() -> int:
            condition = UsageLog.created_at < moment
            if limit is None:
                statement = delete(UsageLog).where(condition)
            else:
                oldest = select(UsageLog.id).where(condition).order_by(UsageLog.id).limit(limit)
                statement = delete(UsageLog).where(UsageLog.id.in_(oldest))
            result = await self._session.execute(statement)
            await self._session.flush()
            return int(getattr(result, "rowcount", 0) or 0)

        return await self._guard("purge_old_logs", work)

    async def count_older_than(self, cutoff: datetime) -> int:
        """How many logs were written before ``cutoff`` (what a purge would delete)."""
        moment = self._utc(cutoff)

        async def work() -> int:
            statement = (
                select(func.count()).select_from(UsageLog).where(UsageLog.created_at < moment)
            )
            return int((await self._session.execute(statement)).scalar_one())

        return await self._guard("count_older_than", work)

    @staticmethod
    def _utc(moment: datetime) -> datetime:
        if moment.tzinfo is None:
            raise ValueError("a cutoff needs a time zone (use UTC)")
        return moment.astimezone(timezone.utc)
