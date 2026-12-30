"""Usage and quota: the business rules around the usage logs. The data access is a repository's.

This service decides *what the numbers mean* (the period is the calendar month in UTC, the tokens
of a call are its input and its output, the quota left never goes below zero); it asks the
repositories for the data and the repositories know nothing of these rules. It imports no
SQLAlchemy and has no query in it.
"""

import contextlib
import logging
import time
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import anyio

from app.core.exceptions import BaseAppException, RecordNotFoundError
from app.core.usage import UsageMeter, UsageOperation
from app.db.repositories import UsageLogRepository, UserRepository
from app.schemas.accounts import UsageLogCreate, UsageLogRead, UsageSummary
from app.services.crm.outbox import CrmOutboxWriter

logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def month_bounds(moment: datetime) -> tuple[datetime, datetime]:
    """The first instant of the month of ``moment`` and of the next month (UTC)."""
    start = moment.astimezone(timezone.utc).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    )
    december = start.month == 12
    following = start.replace(
        year=start.year + int(december), month=1 if december else start.month + 1
    )
    return start, following


class UsageService:
    """Record what operations cost, and tell how much of the quota is used."""

    def __init__(
        self,
        usage: UsageLogRepository,
        users: UserRepository,
        *,
        clock: Callable[[], datetime] = utc_now,
        outbox: CrmOutboxWriter | None = None,
    ) -> None:
        self._usage = usage
        self._users = users
        self._outbox = outbox
        self._clock = clock

    async def record(self, entry: UsageLogCreate) -> UsageLogRead:
        """Write one usage log and commit it at once (a cost must not be lost).

        Raises:
            DatabaseIntegrityError: The account (or the key) does not exist.
            DatabaseOperationError: The database failed; nothing was written.
        """
        log = await self._usage.create(entry)
        await self._usage.commit()
        return UsageLogRead.model_validate(log)

    @asynccontextmanager
    async def track(
        self,
        operation: UsageOperation,
        user_id: uuid.UUID,
        *,
        crm_source: str | None = None,
    ) -> AsyncIterator[UsageMeter]:
        """Record what an operation cost, whether it works or not.

        Use it around the work and report the LLM tokens to the meter it gives (wrap the provider
        in ``MeteredLLMProvider``). When the block ends one usage log is written: the time it
        took, the tokens, the model, whether it succeeded, and, if not, the error *code*. Never
        the message of an error, and never anything the operation worked on.

        ``crm_source`` opts the call in to a CRM event in the same transaction (``"web"``, a main
        domain, or ``""`` for an event without a source); ``None`` writes no event.

        A usage log that cannot be written is logged and dropped: it must neither hide the error of
        the operation nor throw away a result that was already paid for.
        """
        meter = UsageMeter()
        started = time.perf_counter()
        error_code: str | None = None
        try:
            yield meter
        except BaseAppException as error:
            error_code = error.code
            raise
        except Exception:
            error_code = "internal_error"
            raise
        except BaseException:  # the client went away: the work was still paid for
            error_code = "cancelled"
            raise
        finally:
            with anyio.CancelScope(shield=True):  # a cancelled request still writes its log
                await self._record_outcome(
                    operation, user_id, meter, started, error_code, crm_source
                )

    async def _record_outcome(
        self,
        operation: UsageOperation,
        user_id: uuid.UUID,
        meter: UsageMeter,
        started: float,
        error_code: str | None,
        crm_source: str | None = None,
    ) -> None:
        try:
            entry = UsageLogCreate(
                user_id=user_id,
                operation=operation,
                model=meter.model[:64] if meter.model else None,
                input_tokens=meter.input_tokens,
                output_tokens=meter.output_tokens,
                duration_ms=int((time.perf_counter() - started) * 1000),
                success=error_code is None,
                error_code=error_code,
            )
            if self._outbox is None or crm_source is None:
                await self.record(entry)
                return
            log = await self._usage.create(entry)
            log_id = log.id
            await self._usage.commit()  # the usage log is safe before the event is tried
            try:
                await self._outbox.add_activity(
                    user_id=user_id,
                    usage_log_id=log_id,
                    operation=operation,
                    success=entry.success,
                    ms=entry.duration_ms,
                    tokens=entry.input_tokens + entry.output_tokens,
                    source=crm_source or None,
                    summary=meter.crm_summary,
                )
                await self._usage.commit()
            except Exception as error:  # the event is lost, never the usage log
                logger.error("crm_outbox_write_failed error_type=%s", type(error).__name__)
                with contextlib.suppress(Exception):
                    await self._usage.rollback()
        except Exception as error:
            logger.error(
                "usage_record_failed operation=%s error_type=%s", operation, type(error).__name__
            )

    async def end_read(self) -> None:
        """Give the connection back after a read, so no transaction stays open while a model is
        asked (a read left nothing to keep: the rollback is the lightest way to end it)."""
        await self._usage.rollback()

    async def month_to_date(self, user_id: uuid.UUID) -> UsageSummary:
        """Tokens used this month against the monthly quota of the account.

        Raises:
            RecordNotFoundError: There is no such account.
        """
        user = await self._users.get(user_id)
        if user is None:
            raise RecordNotFoundError("There is no such account")
        start, end = month_bounds(self._clock())
        totals = await self._usage.sum_tokens(user_id, since=start, until=end)
        used = totals.input_tokens + totals.output_tokens
        quota = user.monthly_token_quota
        return UsageSummary(
            user_id=user_id,
            period_start=start,
            period_end=end,
            input_tokens=totals.input_tokens,
            output_tokens=totals.output_tokens,
            tokens_used=used,
            monthly_token_quota=quota,
            tokens_remaining=max(0, quota - used),
            over_quota=used > quota,
        )
