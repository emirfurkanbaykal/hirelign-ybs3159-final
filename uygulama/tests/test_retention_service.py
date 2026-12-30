"""The retention job: expired usage logs are deleted in batches, and it says only how many."""

import logging
import re
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DatabaseOperationError
from app.db.models import UsageLog
from app.db.repositories import UsageLogRepository
from app.services.retention import PurgeReport, RetentionService
from tests.db_helpers import at, fresh_database, make_user, usage_row

pytestmark = pytest.mark.anyio

NOW = at(2026, 11, 21, 12)


async def seed(session, *ages: float):  # type: ignore[no-untyped-def]
    user = make_user()
    session.add(user)
    for age in ages:
        session.add(usage_row(user, NOW - timedelta(days=age), input_tokens=int(age * 10)))
    await session.commit()
    return user


async def ages(session) -> list[int]:  # type: ignore[no-untyped-def]
    rows = (await session.execute(select(UsageLog.input_tokens))).scalars().all()
    return sorted(int(tokens) // 10 for tokens in rows)


def service(session: AsyncSession, **options: int) -> RetentionService:
    options.setdefault("retention_days", 90)
    return RetentionService(UsageLogRepository(session), clock=lambda: NOW, **options)


# === what is kept and what goes =====================================================


async def test_logs_older_than_the_retention_period_are_permanently_deleted() -> None:
    async with fresh_database() as db, db.session() as session:
        await seed(session, 400, 150, 91, 90.01, 89, 10, 0.5)

        report = await service(session).purge()

        assert report.deleted == 4 and report.retention_days == 90
        assert await ages(session) == [0, 10, 89]


async def test_the_boundary_is_strict_a_log_of_exactly_90_days_is_kept() -> None:
    async with fresh_database() as db, db.session() as session:
        await seed(session, 90, 90.0001)

        report = await service(session).purge()

        assert report.deleted == 1
        assert await ages(session) == [90]


async def test_the_period_comes_from_the_setting_not_from_a_constant() -> None:
    async with fresh_database() as db, db.session() as session:
        await seed(session, 200, 100, 40, 10)

        assert (await service(session, retention_days=365).purge()).deleted == 0
        assert (await service(session, retention_days=45).purge()).deleted == 2
        assert await ages(session) == [10, 40]


async def test_the_cutoff_is_now_minus_the_period() -> None:
    async with fresh_database() as db, db.session() as session:
        assert service(session, retention_days=90).cutoff() == NOW - timedelta(days=90)


async def test_another_run_deletes_nothing_more() -> None:
    async with fresh_database() as db, db.session() as session:
        await seed(session, 200, 100, 5)
        job = service(session)

        first, second = await job.purge(), await job.purge()

        assert (first.deleted, second.deleted) == (2, 0)


async def test_a_log_that_becomes_old_enough_later_goes_at_the_next_run() -> None:
    async with fresh_database() as db, db.session() as session:
        await seed(session, 80)
        assert (await service(session).purge()).deleted == 0
        later = RetentionService(
            UsageLogRepository(session), retention_days=90, clock=lambda: NOW + timedelta(days=11)
        )

        assert (await later.purge()).deleted == 1


# === silent execution =============================================================


async def test_with_nothing_to_delete_it_returns_zero_without_an_error_or_a_commit() -> None:
    async with fresh_database() as db, db.session() as session:
        await seed(session, 1, 2, 3)
        repository = UsageLogRepository(session)
        repository.commit = AsyncMock()  # type: ignore[method-assign]

        report = await RetentionService(repository, retention_days=90, clock=lambda: NOW).purge()

        assert (report.deleted, report.batches) == (0, 0)
        repository.commit.assert_not_awaited()


async def test_an_empty_database_is_fine() -> None:
    async with fresh_database() as db, db.session() as session:
        report = await service(session).purge()

        assert isinstance(report, PurgeReport) and report.deleted == 0


# === batches ======================================================================


async def test_a_backlog_is_deleted_in_batches_each_committed_on_its_own() -> None:
    async with fresh_database() as db, db.session() as session:
        await seed(session, *[200 + n for n in range(7)], 1)
        repository = UsageLogRepository(session)
        repository.commit = AsyncMock(wraps=repository.commit)  # type: ignore[method-assign]

        report = await RetentionService(
            repository, retention_days=90, batch_size=3, clock=lambda: NOW
        ).purge()

        assert (report.deleted, report.batches) == (7, 3)  # 3 + 3 + 1
        assert repository.commit.await_count == 3
        assert await ages(session) == [1]


async def test_a_backlog_that_fills_the_last_batch_exactly_still_ends() -> None:
    async with fresh_database() as db, db.session() as session:
        await seed(session, *[200 + n for n in range(6)])

        report = await service(session, batch_size=3).purge()

        assert (report.deleted, report.batches) == (6, 2)


async def test_a_failure_in_a_later_batch_keeps_what_the_earlier_ones_deleted() -> None:
    async with fresh_database() as db, db.session() as session:
        await seed(session, *[200 + n for n in range(7)], 1)
        repository = UsageLogRepository(session)
        real = repository.purge_old_logs
        calls = 0

        async def flaky(cutoff, *, limit=None):  # type: ignore[no-untyped-def]
            nonlocal calls
            calls += 1
            if calls == 2:
                raise DatabaseOperationError("The database operation failed (purge_old_logs)")
            return await real(cutoff, limit=limit)

        repository.purge_old_logs = flaky  # type: ignore[method-assign]
        job = RetentionService(repository, retention_days=90, batch_size=3, clock=lambda: NOW)

        with pytest.raises(DatabaseOperationError):
            await job.purge()

        remaining = await ages(session)
        assert len(remaining) == 5  # 3 were deleted and committed, the 4 left old ones and 1 new


@pytest.mark.parametrize(
    "options", [{"retention_days": 0}, {"retention_days": 90, "batch_size": 0}]
)
async def test_a_period_or_a_batch_below_one_is_refused(options: dict[str, int]) -> None:
    async with fresh_database() as db, db.session() as session:
        with pytest.raises(ValueError):
            RetentionService(UsageLogRepository(session), **options)  # type: ignore[arg-type]


# === preview ======================================================================


async def test_a_preview_counts_and_deletes_nothing() -> None:
    async with fresh_database() as db, db.session() as session:
        await seed(session, 200, 100, 5)

        assert await service(session).preview() == 2
        assert await ages(session) == [5, 100, 200]


# === audit: how many, never who =====================================================


async def test_the_audit_line_holds_the_count_and_the_period_and_no_id(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with fresh_database() as db, db.session() as session:
        user = await seed(session, 200, 100, 5)
        with caplog.at_level(logging.DEBUG):
            await service(session).purge()

    lines = [r.getMessage() for r in caplog.records if r.name == "app.services.retention.service"]
    assert lines == ["retention_purge deleted=2 retention_days=90 batches=1"]
    everything = "\n".join(r.getMessage() for r in caplog.records)
    assert str(user.id) not in everything and user.id.hex not in everything
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", everything)  # no uuid of any kind


async def test_the_audit_line_is_written_even_when_nothing_was_deleted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with fresh_database() as db, db.session() as session:
        with caplog.at_level(logging.INFO):
            await service(session).purge()

    assert [r.getMessage() for r in caplog.records] == [
        "retention_purge deleted=0 retention_days=90 batches=0"
    ]


async def test_nothing_but_usage_logs_is_deleted() -> None:
    from app.db.models import User

    async with fresh_database() as db, db.session() as session:
        await seed(session, 500)

        await service(session).purge()

        assert (await session.execute(select(func.count()).select_from(User))).scalar_one() == 1
