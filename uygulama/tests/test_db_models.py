"""The tables: defaults, constraints, and what happens to the rows that belong to an account."""

import re
import uuid
from pathlib import Path

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.core.usage import USAGE_OPERATIONS
from app.db.models import DEFAULT_MONTHLY_TOKEN_QUOTA, ApiKey, UsageLog, User
from tests.db_helpers import fresh_database, key_hash, make_key, make_usage, make_user

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parent.parent


async def count(session: object, model: type) -> int:
    return int((await session.execute(select(func.count()).select_from(model))).scalar_one())  # type: ignore[attr-defined]


# === accounts =========================================================================


async def test_a_new_account_gets_its_defaults_from_the_database() -> None:
    async with fresh_database() as database:
        async with database.session() as session:
            session.add(make_user())
        async with database.session() as session:
            user = (await session.execute(select(User))).scalar_one()

    assert isinstance(user.id, uuid.UUID)
    assert (user.plan, user.monthly_token_quota, user.is_active) == (
        "free",
        DEFAULT_MONTHLY_TOKEN_QUOTA,
        True,
    )
    assert user.created_at is not None and user.updated_at is not None


async def test_the_database_fills_the_defaults_of_a_row_the_application_did_not_make() -> None:
    from sqlalchemy import text

    async with fresh_database() as database, database.session() as session:
        await session.execute(
            text("INSERT INTO users (id) VALUES ('11111111111111111111111111111111')")
        )
        row = (
            await session.execute(text("SELECT plan, monthly_token_quota, is_active FROM users"))
        ).one()

    assert tuple(row) == ("free", DEFAULT_MONTHLY_TOKEN_QUOTA, 1)


async def test_a_negative_quota_is_refused() -> None:
    async with fresh_database() as database:
        with pytest.raises(IntegrityError, match="monthly_token_quota_non_negative"):
            async with database.session() as session:
                session.add(make_user(monthly_token_quota=-1))


async def test_a_quota_of_zero_is_allowed() -> None:
    async with fresh_database() as database:
        async with database.session() as session:
            session.add(make_user(monthly_token_quota=0))
        async with database.session() as session:
            assert await count(session, User) == 1


def test_the_update_time_is_refreshed_by_the_database_on_every_update() -> None:
    column = User.__table__.c.updated_at

    assert column.onupdate is not None and column.server_default is not None


# === API keys =========================================================================


async def test_an_api_key_is_found_by_its_hash_and_its_prefix() -> None:
    async with fresh_database() as database:
        async with database.session() as session:
            user = make_user()
            session.add_all([user, make_key(user, "sk-abcdef-1234")])
        async with database.session() as session:
            found = (
                await session.execute(
                    select(ApiKey).where(ApiKey.key_hash == key_hash("sk-abcdef-1234"))
                )
            ).scalar_one()
            by_prefix = (
                await session.execute(select(ApiKey).where(ApiKey.key_prefix == "sk-abcde"))
            ).scalar_one()

    assert found.id == by_prefix.id and found.revoked_at is None and found.last_used_at is None


async def test_two_keys_cannot_have_the_same_hash() -> None:
    async with fresh_database() as database:
        with pytest.raises(IntegrityError, match="uq_api_keys_key_hash|UNIQUE"):
            async with database.session() as session:
                user = make_user()
                session.add_all([user, make_key(user, "sk-same"), make_key(user, "sk-same")])


@pytest.mark.parametrize("bad", ["sk-the-key-itself", "a" * 63, "a" * 65, ""])
async def test_only_a_sha256_hash_can_be_stored_never_the_key_itself(bad: str) -> None:
    async with fresh_database() as database:
        with pytest.raises(IntegrityError, match="key_hash_is_sha256_hex"):
            async with database.session() as session:
                user = make_user()
                session.add_all([user, ApiKey(user_id=user.id, key_prefix="sk-", key_hash=bad)])


async def test_a_key_must_belong_to_an_existing_account() -> None:
    async with fresh_database() as database:
        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            async with database.session() as session:
                session.add(ApiKey(user_id=uuid.uuid4(), key_prefix="sk-", key_hash=key_hash()))


# === usage ============================================================================


async def test_a_usage_row_numbers_itself_and_defaults_to_a_successful_free_call() -> None:
    async with fresh_database() as database:
        async with database.session() as session:
            user = make_user()
            session.add_all(
                [user, make_usage(user), make_usage(user, operation="pdf_render", input_tokens=10)]
            )
        async with database.session() as session:
            rows = (await session.execute(select(UsageLog).order_by(UsageLog.id))).scalars().all()

    assert [row.id for row in rows] == [1, 2]
    assert (rows[0].input_tokens, rows[0].output_tokens, rows[0].duration_ms, rows[0].success) == (
        0,
        0,
        0,
        True,
    )
    assert (
        rows[1].input_tokens == 10 and rows[0].error_code is None and rows[0].created_at is not None
    )


@pytest.mark.parametrize("operation", USAGE_OPERATIONS)
async def test_every_known_operation_can_be_logged(operation: str) -> None:
    async with fresh_database() as database:
        async with database.session() as session:
            user = make_user()
            session.add_all([user, make_usage(user, operation=operation)])
        async with database.session() as session:
            assert await count(session, UsageLog) == 1


@pytest.mark.parametrize(
    "operation", ["", "CV_PARSE", "resume_upload", "free text about a candidate"]
)
async def test_an_operation_that_is_not_in_the_list_is_refused_so_the_column_cannot_hold_free_text(
    operation: str,
) -> None:
    async with fresh_database() as database:
        with pytest.raises(IntegrityError, match="operation_is_known"):
            async with database.session() as session:
                user = make_user()
                session.add_all([user, make_usage(user, operation=operation)])


@pytest.mark.parametrize(
    ("column", "constraint"),
    [
        ("input_tokens", "input_tokens_non_negative"),
        ("output_tokens", "output_tokens_non_negative"),
        ("duration_ms", "duration_ms_non_negative"),
    ],
)
async def test_a_usage_number_cannot_be_negative(column: str, constraint: str) -> None:
    async with fresh_database() as database:
        with pytest.raises(IntegrityError, match=constraint):
            async with database.session() as session:
                user = make_user()
                session.add_all([user, make_usage(user, **{column: -1})])


async def test_usage_must_belong_to_an_existing_account() -> None:
    async with fresh_database() as database:
        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            async with database.session() as session:
                session.add(UsageLog(user_id=uuid.uuid4(), operation="cv_parse"))


# === what happens to the rows of an account (the right to be forgotten) ===============


async def test_deleting_an_account_deletes_its_keys_and_its_usage() -> None:
    async with fresh_database() as database:
        async with database.session() as session:
            leaving, staying = make_user(), make_user()
            session.add_all(
                [leaving, staying, make_key(leaving, "sk-leaving"), make_key(staying, "sk-staying")]
            )
            session.add_all([make_usage(leaving), make_usage(leaving), make_usage(staying)])
        async with database.session() as session:
            await session.execute(delete(User).where(User.id == leaving.id))
        async with database.session() as session:
            counts = [await count(session, model) for model in (User, ApiKey, UsageLog)]

    assert counts == [1, 1, 1]  # only the other account's rows are left


async def test_revoking_by_deleting_a_key_keeps_the_usage_but_forgets_which_key() -> None:
    async with fresh_database() as database:
        async with database.session() as session:
            user = make_user()
            key = make_key(user)
            session.add_all([user, key, make_usage(user, api_key_id=key.id)])
        async with database.session() as session:
            await session.execute(delete(ApiKey))
        async with database.session() as session:
            usage = (await session.execute(select(UsageLog))).scalar_one()

    assert usage.api_key_id is None and usage.user_id == user.id


async def test_the_orm_relationships_reach_the_children() -> None:
    from sqlalchemy.orm import selectinload

    async with fresh_database() as database:
        async with database.session() as session:
            user = make_user()
            session.add_all([user, make_key(user), make_usage(user)])
        async with database.session() as session:
            loaded = (
                await session.execute(
                    select(User).options(selectinload(User.api_keys), selectinload(User.usage_logs))
                )
            ).scalar_one()

    assert len(loaded.api_keys) == 1 and len(loaded.usage_logs) == 1


# === the model and the migration describe the same thing ==============================


def test_the_operations_of_the_model_and_of_the_last_migration_are_the_same() -> None:
    migration = (ROOT / "migrations" / "versions" / "008_interview_operations.py").read_text(
        "utf-8"
    )
    block = re.search(r"NOW = \(\*BEFORE, (.*?)\)\n", migration, flags=re.S)
    assert block
    added = re.findall(r'"([a-z_]+)"', block.group(1))
    earlier = re.search(r"BEFORE = \(\s*(.*?)\s*\)\n", migration, flags=re.S)
    assert earlier

    assert (*re.findall(r'"([a-z_]+)"', earlier.group(1)), *added) == USAGE_OPERATIONS
