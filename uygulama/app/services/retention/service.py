"""Data retention: usage logs older than the legal period are permanently deleted.

KVKK and GDPR (storage limitation) allow data to be kept only as long as it is needed. A usage log
holds tokens and times, no content, but it is still tied to an account id, so it is not kept
forever: ``MAX_RETENTION_DAYS`` (90 by default) after it is written, it is deleted.

What it guarantees (and the tests check):

* A log is deleted when it is **strictly older** than the retention period; a younger one, and one
  written exactly at the boundary, stays.
* An empty result is normal: nothing old enough means ``deleted=0`` and no exception, no commit.
* The work is done in **batches**, each its own short transaction (``batch_size`` rows), so that a
  large backlog never holds a long lock; the loop always ends (every round deletes rows or stops).
* The audit line says *how many* were deleted and the period, never an account id, a log id or
  a time of any row: ``retention_purge deleted=12 retention_days=90 batches=1``.
* A failure in the middle raises ``DatabaseOperationError``; what earlier batches deleted stays
  deleted (every one of those rows was already expired), nothing else is touched.

It imports no SQLAlchemy and no web framework. It is run by ``scripts/purge_retention.py`` (from
cron or a scheduled task), not inside a request.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.core.security import utc_now
from app.db.repositories import UsageLogRepository

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PurgeReport:
    """What a run did: counts only."""

    deleted: int
    batches: int
    retention_days: int
    cutoff: datetime


class RetentionService:
    """Delete the usage logs that are past their retention period."""

    def __init__(
        self,
        usage: UsageLogRepository,
        *,
        retention_days: int,
        batch_size: int = 5000,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        if retention_days < 1:
            raise ValueError("retention_days must be at least 1")
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        self._usage = usage
        self._retention_days = retention_days
        self._batch_size = batch_size
        self._clock = clock

    def cutoff(self) -> datetime:
        """The moment before which a log is expired (now, minus the retention period)."""
        return self._clock() - timedelta(days=self._retention_days)

    async def preview(self) -> int:
        """How many logs a run would delete now. Changes nothing."""
        return await self._usage.count_older_than(self.cutoff())

    async def purge(self) -> PurgeReport:
        """Permanently delete every expired usage log, a batch at a time.

        Raises:
            DatabaseOperationError: The database failed (earlier batches stay deleted).
        """
        cutoff = self.cutoff()
        deleted = batches = 0
        while True:
            count = await self._usage.purge_old_logs(cutoff, limit=self._batch_size)
            if count:
                await self._usage.commit()  # each batch is a short transaction of its own
                deleted += count
                batches += 1
            if count < self._batch_size:
                break
        logger.info(
            "retention_purge deleted=%d retention_days=%d batches=%d",
            deleted,
            self._retention_days,
            batches,
        )
        return PurgeReport(
            deleted=deleted, batches=batches, retention_days=self._retention_days, cutoff=cutoff
        )
