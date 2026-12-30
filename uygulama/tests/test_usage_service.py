"""The usage service: its rules are its own, and its data access is a repository's."""

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import cast
from unittest.mock import AsyncMock, Mock

import pytest

from app.core.exceptions import DatabaseIntegrityError, RecordNotFoundError
from app.db.models import UsageLog, User
from app.db.repositories import TokenTotals, UsageLogRepository, UserRepository
from app.schemas.accounts import UsageLogCreate, UsageLogRead, UserCreate
from app.services.usage import UsageService, month_bounds
from tests.db_helpers import at, fresh_database, fresh_file_database, usage_row

pytestmark = pytest.mark.anyio

NOW = at(2026, 10, 15, 12)


def entry(user_id: uuid.UUID, **changes: object) -> UsageLogCreate:
    values: dict[str, object] = {
        "user_id": user_id,
        "operation": "optimization",
        "input_tokens": 100,
        "output_tokens": 20,
    }
    return UsageLogCreate.model_validate(values | changes)


# === the month, and what counts as used ===============================================


@pytest.mark.parametrize(
    ("moment", "start", "end"),
    [
        (at(2026, 10, 15, 12), at(2026, 10, 1), at(2026, 11, 1)),
        (at(2026, 10, 1), at(2026, 10, 1), at(2026, 11, 1)),
        (at(2026, 10, 31, 23, 59, 59), at(2026, 10, 1), at(2026, 11, 1)),
        (at(2026, 12, 31, 23, 59, 59), at(2026, 12, 1), at(2027, 1, 1)),
        (at(2024, 2, 29, 12), at(2024, 2, 1), at(2024, 3, 1)),
        (at(2026, 1, 1), at(2026, 1, 1), at(2026, 2, 1)),
    ],
)
def test_the_period_is_the_calendar_month(moment: datetime, start: datetime, end: datetime) -> None:
    assert month_bounds(moment) == (start, end)


def test_the_month_is_the_month_in_utc_whatever_the_clock_says() -> None:
    istanbul = timezone(timedelta(hours=3))

    # 01:30 on 1 November in Istanbul is 22:30 on 31 October UTC: still October.
    assert month_bounds(datetime(2026, 11, 1, 1, 30, tzinfo=istanbul)) == (
        at(2026, 10, 1),
        at(2026, 11, 1),
    )


async def test_only_this_months_tokens_count_against_the_quota() -> None:
    async with fresh_database() as database, database.session() as session:
        users, usage = UserRepository(session), UsageLogRepository(session)
        user = await users.create(UserCreate(monthly_token_quota=1000))
        session.add_all(
            [
                usage_row(user, at(2026, 9, 30, 23, 59, 59), input_tokens=900),
                usage_row(user, at(2026, 10, 1), input_tokens=100, output_tokens=20),
                usage_row(user, at(2026, 10, 31, 23, 59, 59), input_tokens=300, output_tokens=30),
                usage_row(user, at(2026, 11, 1), input_tokens=900),
            ]
        )
        await session.flush()

        summary = await UsageService(usage, users, clock=lambda: NOW).month_to_date(user.id)

        assert (summary.input_tokens, summary.output_tokens, summary.tokens_used) == (400, 50, 450)
        assert (summary.monthly_token_quota, summary.tokens_remaining, summary.over_quota) == (
            1000,
            550,
            False,
        )
        assert (summary.period_start, summary.period_end) == (at(2026, 10, 1), at(2026, 11, 1))


@pytest.mark.parametrize(
    ("quota", "used", "remaining", "over"),
    [
        (1000, 999, 1, False),
        (1000, 1000, 0, False),
        (1000, 1001, 0, True),
        (0, 0, 0, False),
        (0, 5, 0, True),
    ],
)
async def test_the_quota_left_never_goes_below_zero_and_over_means_more_than_the_quota(
    quota: int, used: int, remaining: int, over: bool
) -> None:
    async with fresh_database() as database, database.session() as session:
        users, usage = UserRepository(session), UsageLogRepository(session)
        user = await users.create(UserCreate(monthly_token_quota=quota))
        session.add(usage_row(user, at(2026, 10, 2), input_tokens=used))
        await session.flush()

        summary = await UsageService(usage, users, clock=lambda: NOW).month_to_date(user.id)

        assert (summary.tokens_remaining, summary.over_quota) == (remaining, over)


async def test_an_account_without_usage_has_used_nothing() -> None:
    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)
        user = await users.create(UserCreate(monthly_token_quota=500))

        summary = await UsageService(
            UsageLogRepository(session), users, clock=lambda: NOW
        ).month_to_date(user.id)

        assert (summary.tokens_used, summary.tokens_remaining) == (0, 500)


async def test_an_account_that_does_not_exist_is_not_found() -> None:
    async with fresh_database() as database, database.session() as session:
        service = UsageService(UsageLogRepository(session), UserRepository(session))
        missing = uuid.uuid4()

        with pytest.raises(RecordNotFoundError) as error:
            await service.month_to_date(missing)

        assert (error.value.code, error.value.http_status) == ("not_found", 404)
        assert str(missing) not in str(error.value)


# === writing a usage log ==============================================================


async def test_a_usage_log_is_written_and_committed_at_once(tmp_path: Path) -> None:
    async with fresh_file_database(tmp_path) as database:
        async with database.session_factory() as writer:
            owner = await UserRepository(writer).create(UserCreate())
            await UserRepository(writer).commit()
            log = await UsageService(UsageLogRepository(writer), UserRepository(writer)).record(
                entry(owner.id)
            )

        async with (
            database.session_factory() as reader
        ):  # another session: only committed data is seen
            stored = await UsageLogRepository(reader).get(log.id)

        assert stored is not None and (stored.input_tokens, stored.output_tokens) == (100, 20)


async def test_the_service_hands_back_plain_data_not_a_database_object() -> None:
    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)
        owner = await users.create(UserCreate())

        log = await UsageService(UsageLogRepository(session), users).record(
            entry(owner.id, model="gpt-x")
        )

        assert isinstance(log, UsageLogRead) and not isinstance(log, UsageLog)
        assert (log.operation, log.model, log.user_id) == ("optimization", "gpt-x", owner.id)
        with pytest.raises(Exception, match="frozen"):
            log.model = "other"  # type: ignore[misc]


async def test_the_service_only_calls_methods_of_the_repositories_in_this_order() -> None:
    async with fresh_database() as database, database.session() as session:
        users, usage = UserRepository(session), UsageLogRepository(session)
        owner = await users.create(UserCreate())
        calls = Mock()
        calls.create, calls.commit = AsyncMock(wraps=usage.create), AsyncMock(wraps=usage.commit)
        usage.create, usage.commit = calls.create, calls.commit  # type: ignore[method-assign]
        wanted = entry(owner.id)

        await UsageService(usage, users).record(wanted)

        assert [call[0] for call in calls.mock_calls] == ["create", "commit"]
        calls.create.assert_awaited_once_with(wanted)


async def test_a_log_for_a_missing_account_is_refused_and_the_session_survives() -> None:
    async with fresh_database() as database, database.session() as session:
        users, usage = UserRepository(session), UsageLogRepository(session)
        owner = await users.create(UserCreate())
        service = UsageService(usage, users)

        with pytest.raises(DatabaseIntegrityError):
            await service.record(entry(uuid.uuid4()))

        assert await usage.count() == 0
        # (the rollback also discarded the account made before, in the same unit of work)
        assert await users.get(owner.id) is None
        fresh_owner = await users.create(UserCreate())
        assert (await service.record(entry(fresh_owner.id))).id >= 1


# === independent of the database ======================================================


class FakeUsers:
    """No database at all: the service asks for an account and gets one."""

    def __init__(self, quota: int) -> None:
        self.quota = quota
        self.asked: list[uuid.UUID] = []

    async def get(self, id: uuid.UUID) -> User | None:
        self.asked.append(id)
        return User(id=id, monthly_token_quota=self.quota)


class FakeUsage:
    def __init__(self, totals: TokenTotals) -> None:
        self.totals = totals
        self.windows: list[tuple[datetime, datetime]] = []

    async def sum_tokens(
        self, user_id: uuid.UUID, *, since: datetime, until: datetime
    ) -> TokenTotals:
        self.windows.append((since, until))
        return self.totals


async def test_the_rules_run_with_no_database_when_the_repositories_are_faked() -> None:
    users, usage = FakeUsers(quota=100), FakeUsage(
        TokenTotals(input_tokens=60, output_tokens=70, calls=3)
    )
    service = UsageService(
        cast(UsageLogRepository, usage),
        cast(UserRepository, users),
        clock=lambda: at(2026, 12, 31, 23),
    )

    summary = await service.month_to_date(uuid.uuid4())

    assert (summary.tokens_used, summary.tokens_remaining, summary.over_quota) == (130, 0, True)
    assert usage.windows == [(at(2026, 12, 1), at(2027, 1, 1))]  # the month rule is the service's
    assert len(users.asked) == 1
