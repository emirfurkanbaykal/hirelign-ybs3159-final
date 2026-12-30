"""The repositories on a real (in-memory) database: CRUD, the queries, the unit of work."""

import uuid
from pathlib import Path
from typing import get_args

import pytest
from typing_extensions import get_original_bases

from app.core.exceptions import DatabaseIntegrityError, DatabaseOperationError
from app.db.models import ApiKey, CrmOutbox, UsageLog, User, VaultItem
from app.db.repositories import (
    MAX_PAGE_SIZE,
    ApiKeyRepository,
    BaseRepository,
    CrmOutboxRepository,
    UsageLogRepository,
    UserRepository,
    VaultRepository,
)
from app.schemas.accounts import (
    ApiKeyCreate,
    ApiKeyUpdate,
    NoUpdate,
    UsageLogCreate,
    UserCreate,
    UserUpdate,
)
from tests.db_helpers import at, fresh_database, fresh_file_database, key_hash, usage_row

pytestmark = pytest.mark.anyio


def new_key(user_id: uuid.UUID, secret: str = "sk-one", **changes: object) -> ApiKeyCreate:
    return ApiKeyCreate(
        user_id=user_id, key_prefix=secret[:8], key_hash=key_hash(secret), **changes
    )


# === the generic CRUD (through the account repository) ================================


async def test_create_returns_the_row_with_its_defaults_already_loaded() -> None:
    async with fresh_database() as database, database.session() as session:
        user = await UserRepository(session).create(
            UserCreate(plan="pro", monthly_token_quota=5000)
        )

        # Reading a column the database filled in would fail in async code if it were not loaded.
        assert (
            isinstance(user.id, uuid.UUID)
            and user.created_at is not None
            and user.updated_at is not None
        )
        assert (user.plan, user.monthly_token_quota, user.is_active) == ("pro", 5000, True)


async def test_get_finds_a_row_by_its_key_and_says_none_when_there_is_no_such_row() -> None:
    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)
        created = await users.create(UserCreate())

        assert (await users.get(created.id)) is created
        assert await users.get(uuid.uuid4()) is None


async def test_get_multi_pages_in_a_stable_order() -> None:
    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)
        for _ in range(7):
            await users.create(UserCreate())

        pages = [await users.get_multi(offset=offset, limit=3) for offset in (0, 3, 6, 9)]

        assert [len(page) for page in pages] == [3, 3, 1, 0]
        ids = [user.id for page in pages for user in page]
        assert ids == sorted(ids) and len(set(ids)) == 7
        assert len(await users.get_multi()) == 7


@pytest.mark.parametrize(("offset", "limit"), [(-1, 10), (0, 0), (0, -5), (0, 501)])
async def test_a_page_that_makes_no_sense_is_refused_before_the_database_is_asked(
    offset: int, limit: int
) -> None:
    async with fresh_database() as database, database.session() as session:
        with pytest.raises(ValueError, match="offset|limit"):
            await UserRepository(session).get_multi(offset=offset, limit=limit)


async def test_the_largest_page_is_allowed() -> None:
    async with fresh_database() as database, database.session() as session:
        assert MAX_PAGE_SIZE == 500  # the contract: a page is 500 rows at most
        assert await UserRepository(session).get_multi(limit=500) == []


async def test_count_counts_the_rows() -> None:
    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)
        assert await users.count() == 0
        for _ in range(3):
            await users.create(UserCreate())

        assert await users.count() == 3


async def test_update_changes_only_the_fields_that_are_given() -> None:
    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)
        user = await users.create(UserCreate(plan="free", monthly_token_quota=1000))

        updated = await users.update(user.id, UserUpdate(plan="pro"))

        assert updated is user
        assert (user.plan, user.monthly_token_quota, user.is_active) == ("pro", 1000, True)


async def test_update_can_switch_a_flag_off_and_set_a_quota_to_zero() -> None:
    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)
        user = await users.create(UserCreate())

        await users.update(user.id, UserUpdate(is_active=False, monthly_token_quota=0))

        assert (user.is_active, user.monthly_token_quota) == (False, 0)


async def test_update_can_clear_a_nullable_field_that_is_set_to_none_on_purpose() -> None:
    async with fresh_database() as database, database.session() as session:
        user = await UserRepository(session).create(UserCreate())
        keys = ApiKeyRepository(session)
        key = await keys.create(new_key(user.id, label="laptop", expires_at=at(2030, 1, 1)))

        await keys.update(key.id, ApiKeyUpdate(label=None, revoked_at=at(2026, 10, 1)))

        assert key.label is None and key.revoked_at is not None and key.expires_at is not None


async def test_the_values_the_database_sets_on_an_update_can_be_read_at_once() -> None:
    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)
        user = await users.create(UserCreate())

        updated = await users.update(user.id, UserUpdate(plan="pro"))

        # (reading a column that the database set would fail in async code if it were still expired)
        assert (
            updated is not None
            and updated.updated_at is not None
            and updated.created_at is not None
        )


async def test_an_update_with_nothing_to_change_returns_the_row_untouched() -> None:
    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)
        user = await users.create(UserCreate(plan="pro"))

        assert await users.update(user.id, UserUpdate()) is user and user.plan == "pro"


async def test_update_of_a_row_that_does_not_exist_is_none() -> None:
    async with fresh_database() as database, database.session() as session:
        assert await UserRepository(session).update(uuid.uuid4(), UserUpdate(plan="pro")) is None


async def test_update_refuses_a_field_that_is_not_a_column() -> None:
    from pydantic import BaseModel

    class Rogue(BaseModel):
        not_a_column: int = 1

    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)
        user = await users.create(UserCreate())

        with pytest.raises(ValueError, match="not_a_column"):
            await users.update(user.id, Rogue(not_a_column=5))  # type: ignore[arg-type]


async def test_delete_removes_the_row_and_says_whether_there_was_one() -> None:
    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)
        user = await users.create(UserCreate())

        assert await users.delete(user.id) is True
        assert await users.get(user.id) is None
        assert await users.delete(user.id) is False


async def test_deleting_an_account_deletes_its_keys_and_usage_through_the_database() -> None:
    async with fresh_database() as database, database.session() as session:
        users, keys, usage = (
            UserRepository(session),
            ApiKeyRepository(session),
            UsageLogRepository(session),
        )
        leaving, staying = await users.create(UserCreate()), await users.create(UserCreate())
        for owner in (leaving, staying):
            await keys.create(new_key(owner.id, f"sk-{owner.id.hex[:6]}"))
            await usage.create(UsageLogCreate(user_id=owner.id, operation="cv_parse"))

        await users.delete(leaving.id)

        assert (await users.count(), await keys.count(), await usage.count()) == (1, 1, 1)


# === the queries of each table ========================================================


async def test_active_accounts_are_listed_and_counted() -> None:
    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)
        await users.create(UserCreate())
        await users.create(UserCreate(is_active=False))
        await users.create(UserCreate())

        assert len(await users.list_active()) == 2 and await users.count_active() == 2
        assert len(await users.list_active(limit=1)) == 1
        with pytest.raises(ValueError):
            await users.list_active(limit=0)


async def test_a_key_is_found_by_its_hash() -> None:
    async with fresh_database() as database, database.session() as session:
        user = await UserRepository(session).create(UserCreate())
        keys = ApiKeyRepository(session)
        key = await keys.create(new_key(user.id, "sk-findme"))

        assert (await keys.get_by_hash(key_hash("sk-findme"))) is key
        assert await keys.get_by_hash(key_hash("sk-other")) is None


async def test_the_keys_of_an_account_are_listed_and_only_its_own() -> None:
    async with fresh_database() as database, database.session() as session:
        users, keys = UserRepository(session), ApiKeyRepository(session)
        mine, other = await users.create(UserCreate()), await users.create(UserCreate())
        first = await keys.create(new_key(mine.id, "sk-first"))
        second = await keys.create(new_key(mine.id, "sk-second"))
        await keys.create(new_key(other.id, "sk-theirs"))

        listed = await keys.list_for_user(mine.id)

        assert {key.id for key in listed} == {first.id, second.id}
        assert all(key.user_id == mine.id for key in listed)


async def test_a_usage_log_is_written_and_listed_newest_first() -> None:
    async with fresh_database() as database, database.session() as session:
        user = await UserRepository(session).create(UserCreate())
        usage = UsageLogRepository(session)
        session.add_all([usage_row(user, at(2026, 10, day)) for day in (1, 3, 2)])
        await session.flush()

        listed = await usage.list_for_user(user.id)

        assert [row.created_at.day for row in listed] == [3, 2, 1]
        assert [row.id for row in await usage.list_for_user(user.id, offset=1, limit=1)] == [
            listed[1].id
        ]


async def test_a_usage_log_keeps_what_it_is_given() -> None:
    async with fresh_database() as database, database.session() as session:
        user = await UserRepository(session).create(UserCreate())

        log = await UsageLogRepository(session).create(
            UsageLogCreate(
                user_id=user.id,
                operation="optimization",
                model="gpt-x",
                input_tokens=120,
                output_tokens=30,
                duration_ms=900,
                success=False,
                error_code="llm_unavailable",
            )
        )

        assert isinstance(log, UsageLog) and log.id >= 1 and log.created_at is not None
        assert (log.operation, log.model, log.input_tokens, log.output_tokens) == (
            "optimization",
            "gpt-x",
            120,
            30,
        )
        assert (log.duration_ms, log.success, log.error_code) == (900, False, "llm_unavailable")


async def test_tokens_are_summed_over_the_period_start_included_end_excluded() -> None:
    async with fresh_database() as database, database.session() as session:
        users, usage = UserRepository(session), UsageLogRepository(session)
        mine, other = await users.create(UserCreate()), await users.create(UserCreate())
        session.add_all(
            [
                usage_row(
                    mine, at(2026, 9, 30, 23, 59, 59), input_tokens=1000, output_tokens=1000
                ),  # before
                usage_row(
                    mine, at(2026, 10, 1), input_tokens=10, output_tokens=1
                ),  # the first instant
                usage_row(mine, at(2026, 10, 15), input_tokens=20, output_tokens=2),
                usage_row(mine, at(2026, 10, 31, 23, 59, 59), input_tokens=30, output_tokens=3),
                usage_row(
                    mine, at(2026, 11, 1), input_tokens=1000, output_tokens=1000
                ),  # the end: excluded
                usage_row(
                    other, at(2026, 10, 15), input_tokens=500, output_tokens=500
                ),  # someone else's
            ]
        )
        await session.flush()

        totals = await usage.sum_tokens(mine.id, since=at(2026, 10, 1), until=at(2026, 11, 1))

        assert (totals.input_tokens, totals.output_tokens, totals.calls) == (60, 6, 3)


async def test_the_sum_of_nothing_is_zero_not_none() -> None:
    async with fresh_database() as database, database.session() as session:
        user = await UserRepository(session).create(UserCreate())

        totals = await UsageLogRepository(session).sum_tokens(
            user.id, since=at(2026, 10, 1), until=at(2026, 11, 1)
        )

        assert (totals.input_tokens, totals.output_tokens, totals.calls) == (0, 0, 0)


async def test_old_usage_can_be_deleted_and_the_number_is_reported() -> None:
    async with fresh_database() as database, database.session() as session:
        user = await UserRepository(session).create(UserCreate())
        usage = UsageLogRepository(session)
        session.add_all(
            [
                usage_row(user, at(2025, 1, 1)),
                usage_row(user, at(2025, 6, 1)),
                usage_row(user, at(2026, 10, 1)),
            ]
        )
        await session.flush()

        assert await usage.purge_old_logs(at(2026, 1, 1)) == 2
        assert await usage.count() == 1


async def test_a_usage_log_is_append_only() -> None:
    async with fresh_database() as database, database.session() as session:
        user = await UserRepository(session).create(UserCreate())
        usage = UsageLogRepository(session)
        log = await usage.create(
            UsageLogCreate(user_id=user.id, operation="cv_parse", input_tokens=5)
        )

        with pytest.raises(DatabaseOperationError, match="append-only"):
            await usage.update(log.id, NoUpdate())

        assert log.input_tokens == 5


# === the unit of work: the repository flushes, the caller commits =====================


async def test_nothing_is_committed_until_the_caller_commits(tmp_path: Path) -> None:
    async with (
        fresh_file_database(tmp_path) as database,
        database.session_factory() as writer,
        database.session_factory() as reader,
    ):
        user = await UserRepository(writer).create(UserCreate())

        assert await UserRepository(reader).get(user.id) is None  # flushed, not committed

        await UserRepository(writer).commit()

        assert await UserRepository(reader).get(user.id) is not None


async def test_work_that_is_never_committed_is_gone_when_the_session_closes(tmp_path: Path) -> None:
    async with fresh_file_database(tmp_path) as database:
        async with database.session_factory() as session:
            await UserRepository(session).create(UserCreate())
        async with database.session_factory() as session:
            assert await UserRepository(session).count() == 0


async def test_the_repositories_of_one_session_share_one_unit_of_work() -> None:
    async with fresh_database() as database, database.session() as session:
        users, keys = UserRepository(session), ApiKeyRepository(session)
        user = await users.create(UserCreate())
        await keys.create(new_key(user.id))

        await keys.rollback()  # one rollback discards what every repository of the session flushed

        assert (await users.count(), await keys.count()) == (0, 0)


# === the generic base =================================================================


async def test_a_repository_needs_a_model_with_a_single_column_key() -> None:
    from sqlalchemy import Column, Integer, MetaData, Table

    from app.core.database import Base

    class Composite(Base):
        __table__ = Table(
            "composite_probe",
            MetaData(),
            Column("a", Integer, primary_key=True),
            Column("b", Integer, primary_key=True),
        )

    async with fresh_database() as database, database.session() as session:
        with pytest.raises(TypeError, match="single-column primary key"):
            BaseRepository(Composite, session)


def test_every_table_has_its_repository() -> None:
    repositories = {
        UserRepository: User,
        ApiKeyRepository: ApiKey,
        UsageLogRepository: UsageLog,
        VaultRepository: VaultItem,
        CrmOutboxRepository: CrmOutbox,
    }
    from app.core.database import Base

    assert {model.__tablename__ for model in repositories.values()} == set(Base.metadata.tables)
    for repository, model in repositories.items():
        assert issubclass(repository, BaseRepository)
        assert get_args(get_original_bases(repository)[0])[0] is model


async def test_a_duplicate_key_is_a_conflict_not_a_crash() -> None:
    async with fresh_database() as database, database.session() as session:
        user = await UserRepository(session).create(UserCreate())
        keys = ApiKeyRepository(session)
        await keys.create(new_key(user.id, "sk-twice"))

        with pytest.raises(DatabaseIntegrityError):
            await keys.create(new_key(user.id, "sk-twice"))
