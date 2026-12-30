"""``UsageLogRepository.purge_old_logs``: a DELETE with a date filter, with dates in the past."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.db.models import ApiKey, UsageLog, User
from app.db.repositories import UsageLogRepository
from tests.db_helpers import at, fresh_database, make_key, make_user, usage_row

pytestmark = pytest.mark.anyio

NOW = at(2026, 11, 21, 12)


async def count(session, model) -> int:  # type: ignore[no-untyped-def]
    return int((await session.execute(select(func.count()).select_from(model))).scalar_one())


async def logs_aged(session, user: User, *days: float) -> None:  # type: ignore[no-untyped-def]
    """One usage log for each age in days (counted back from NOW)."""
    for age in days:
        session.add(usage_row(user, NOW - timedelta(days=age), input_tokens=int(age * 10)))
    await session.flush()


async def ages_left(session) -> list[int]:  # type: ignore[no-untyped-def]
    rows = (await session.execute(select(UsageLog.input_tokens).order_by(UsageLog.id))).scalars()
    return sorted(int(tokens) // 10 for tokens in rows)


# === what is deleted =================================================================


async def test_logs_older_than_the_cutoff_are_deleted_and_younger_ones_stay() -> None:
    async with fresh_database() as db, db.session() as session:
        user = make_user()
        session.add(user)
        await logs_aged(session, user, 400, 120, 91, 89, 30, 1)

        deleted = await UsageLogRepository(session).purge_old_logs(NOW - timedelta(days=90))

        assert deleted == 3
        assert await ages_left(session) == [1, 30, 89]


async def test_a_log_exactly_at_the_cutoff_stays_and_one_a_second_older_goes() -> None:
    async with fresh_database() as db, db.session() as session:
        user = make_user()
        cutoff = NOW - timedelta(days=90)
        session.add_all(
            [
                usage_row(user, cutoff, input_tokens=1),
                usage_row(user, cutoff - timedelta(seconds=1), input_tokens=2),
                usage_row(user, cutoff + timedelta(seconds=1), input_tokens=3),
            ]
        )
        session.add(user)
        await session.flush()

        deleted = await UsageLogRepository(session).purge_old_logs(cutoff)

        assert deleted == 1
        left = (await session.execute(select(UsageLog.input_tokens))).scalars().all()
        assert sorted(left) == [1, 3]


async def test_nothing_old_enough_is_not_an_error_and_deletes_nothing() -> None:
    async with fresh_database() as db, db.session() as session:
        user = make_user()
        session.add(user)
        await logs_aged(session, user, 1, 2, 3)

        assert await UsageLogRepository(session).purge_old_logs(NOW - timedelta(days=90)) == 0

        assert await count(session, UsageLog) == 3


async def test_an_empty_table_is_not_an_error_either() -> None:
    async with fresh_database() as db, db.session() as session:
        repository = UsageLogRepository(session)

        assert await repository.purge_old_logs(NOW) == 0
        assert await repository.purge_old_logs(NOW, limit=10) == 0
        assert await repository.count_older_than(NOW) == 0


async def test_it_deletes_the_logs_of_every_account_and_nothing_else() -> None:
    async with fresh_database() as db, db.session() as session:
        first, second = make_user(), make_user()
        session.add_all([first, second])
        await session.flush()
        session.add(make_key(first))
        await logs_aged(session, first, 200, 5)
        await logs_aged(session, second, 300, 6)

        deleted = await UsageLogRepository(session).purge_old_logs(NOW - timedelta(days=90))

        assert deleted == 2
        assert await ages_left(session) == [5, 6]
        assert (await count(session, User), await count(session, ApiKey)) == (2, 1)  # untouched


# === batches ========================================================================


async def test_a_limit_deletes_the_oldest_first_and_no_more_than_it_says() -> None:
    async with fresh_database() as db, db.session() as session:
        user = make_user()
        session.add(user)
        await logs_aged(session, user, 500, 400, 300, 200, 100, 5)
        repository = UsageLogRepository(session)
        cutoff = NOW - timedelta(days=90)

        assert await repository.purge_old_logs(cutoff, limit=2) == 2
        assert await repository.count_older_than(cutoff) == 3
        assert await repository.purge_old_logs(cutoff, limit=2) == 2
        assert await repository.purge_old_logs(cutoff, limit=2) == 1
        assert await repository.purge_old_logs(cutoff, limit=2) == 0

        assert await ages_left(session) == [5]


@pytest.mark.parametrize("limit", [0, -1])
async def test_a_limit_below_one_is_refused(limit: int) -> None:
    async with fresh_database() as db, db.session() as session:
        with pytest.raises(ValueError, match="limit"):
            await UsageLogRepository(session).purge_old_logs(NOW, limit=limit)


# === the cutoff is a moment, in UTC ================================================


async def test_a_cutoff_without_a_time_zone_is_refused() -> None:
    async with fresh_database() as db, db.session() as session:
        repository = UsageLogRepository(session)

        with pytest.raises(ValueError, match="time zone"):
            await repository.purge_old_logs(datetime(2026, 8, 1))
        with pytest.raises(ValueError, match="time zone"):
            await repository.count_older_than(datetime(2026, 8, 1))


async def test_a_cutoff_in_another_zone_is_the_same_moment() -> None:
    async with fresh_database() as db, db.session() as session:
        user = make_user()
        session.add(user)
        session.add(usage_row(user, at(2026, 8, 1, 10), input_tokens=1))
        await session.flush()
        istanbul = timezone(timedelta(hours=3))
        repository = UsageLogRepository(session)

        # 12:59 in Istanbul is 09:59 UTC: the row of 10:00 UTC is not older than that moment.
        assert await repository.count_older_than(datetime(2026, 8, 1, 12, 59, tzinfo=istanbul)) == 0
        # 13:01 in Istanbul is 10:01 UTC: now it is.
        assert await repository.count_older_than(datetime(2026, 8, 1, 13, 1, tzinfo=istanbul)) == 1


async def test_counting_changes_nothing() -> None:
    async with fresh_database() as db, db.session() as session:
        user = make_user()
        session.add(user)
        await logs_aged(session, user, 200, 100, 1)

        assert await UsageLogRepository(session).count_older_than(NOW - timedelta(days=90)) == 2
        assert await count(session, UsageLog) == 3


# === the repository does not commit ================================================


async def test_the_delete_waits_for_the_commit_and_a_rollback_undoes_it() -> None:
    async with fresh_database() as db, db.session() as session:
        user = make_user()
        session.add(user)
        await logs_aged(session, user, 200, 1)
        await session.commit()
        repository = UsageLogRepository(session)

        await repository.purge_old_logs(NOW - timedelta(days=90))
        await repository.rollback()

        assert await count(session, UsageLog) == 2


async def test_a_database_failure_is_a_domain_error(monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.exc import OperationalError

    from app.core.exceptions import DatabaseOperationError

    async with fresh_database() as db, db.session() as session:

        async def broken(*_a: object, **_k: object) -> None:
            raise OperationalError("DELETE FROM usage_logs", {}, Exception("x"))

        monkeypatch.setattr(session, "execute", broken)
        with pytest.raises(DatabaseOperationError, match=r"\(purge_old_logs\)"):
            await UsageLogRepository(session).purge_old_logs(NOW)


# === batches: the oldest go first, and the count honours the same boundary ===========


async def test_a_limited_purge_removes_the_oldest_rows_first() -> None:
    async with fresh_database() as db, db.session() as session:
        user = make_user()
        session.add(user)
        await logs_aged(session, user, 200, 150, 120, 100)  # inserted oldest first

        deleted = await UsageLogRepository(session).purge_old_logs(
            NOW - timedelta(days=90), limit=2
        )

        assert deleted == 2
        assert await ages_left(session) == [100, 120]


async def test_count_older_than_leaves_a_log_exactly_at_the_cutoff_out() -> None:
    async with fresh_database() as db, db.session() as session:
        user = make_user()
        cutoff = NOW - timedelta(days=90)
        session.add_all(
            [
                usage_row(user, cutoff, input_tokens=1),
                usage_row(user, cutoff - timedelta(seconds=1), input_tokens=2),
            ]
        )
        session.add(user)
        await session.flush()

        assert await UsageLogRepository(session).count_older_than(cutoff) == 1
