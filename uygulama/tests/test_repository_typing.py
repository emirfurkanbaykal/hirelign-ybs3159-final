"""The type system follows the data: mypy knows what a repository returns and what it accepts.

Two layers. The functions below are checked by the project's own ``mypy`` run: ``assert_type``
fails there if an inferred type is not exactly the expected one, and a ``# type: ignore`` on a
*wrong* call fails there as "unused" if mypy does not in fact reject that call. The last tests ask
mypy about a snippet from inside the test run, so that ``pytest`` alone proves the claim too.
"""

import re
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import get_args

import pytest
from mypy import api as mypy_api
from sqlalchemy.ext.asyncio import AsyncSession
from typing_extensions import assert_type, get_original_bases

from app.db.models import ApiKey, UsageLog, User
from app.db.repositories import (
    ApiKeyRepository,
    BaseRepository,
    TokenTotals,
    UsageLogRepository,
    UserRepository,
)
from app.schemas.accounts import (
    ApiKeyCreate,
    ApiKeyUpdate,
    NoUpdate,
    UsageLogCreate,
    UserCreate,
    UserUpdate,
)
from tests.db_helpers import at, fresh_database, key_hash

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parent.parent
UID = uuid.uuid4()


# === what a repository returns: checked by the project's mypy run =====================


async def inferred_types(session: AsyncSession) -> None:
    users, keys, usage = (
        UserRepository(session),
        ApiKeyRepository(session),
        UsageLogRepository(session),
    )

    assert_type(await users.get(UID), User | None)
    assert_type(await users.get_multi(), Sequence[User])
    assert_type(await users.create(UserCreate()), User)
    assert_type(await users.update(UID, UserUpdate(plan="pro")), User | None)
    assert_type(await users.delete(UID), bool)
    assert_type(await users.count(), int)
    assert_type(await users.list_active(), Sequence[User])

    assert_type(await keys.get(UID), ApiKey | None)
    assert_type(
        await keys.create(ApiKeyCreate(user_id=UID, key_prefix="sk", key_hash=key_hash())), ApiKey
    )
    assert_type(await keys.update(UID, ApiKeyUpdate()), ApiKey | None)
    assert_type(await keys.get_by_hash(key_hash()), ApiKey | None)
    assert_type(await keys.list_for_user(UID), Sequence[ApiKey])

    assert_type(await usage.get(1), UsageLog | None)
    assert_type(await usage.create(UsageLogCreate(user_id=UID, operation="cv_parse")), UsageLog)
    assert_type(await usage.update(1, NoUpdate()), UsageLog | None)
    assert_type(
        await usage.sum_tokens(UID, since=at(2026, 1, 1), until=at(2026, 2, 1)), TokenTotals
    )

    user = await users.create(UserCreate())
    assert_type(user.id, uuid.UUID)
    assert_type(user.monthly_token_quota, int)
    assert_type(user.created_at.year, int)


def the_concrete_repositories_are_the_generic_base_with_their_types(session: AsyncSession) -> None:
    generic_users: BaseRepository[User, uuid.UUID, UserCreate, UserUpdate] = UserRepository(session)
    generic_usage: BaseRepository[UsageLog, int, UsageLogCreate, NoUpdate] = UsageLogRepository(
        session
    )

    assert generic_users is not None and generic_usage is not None


# === what a repository refuses: each ignore below is only valid if mypy really rejects the call ===


async def wrong_calls(session: AsyncSession) -> None:
    users, usage = UserRepository(session), UsageLogRepository(session)

    await users.get(1)  # type: ignore[arg-type]  # an account has a UUID, not an int
    await usage.get(UID)  # type: ignore[arg-type]  # a usage log has an int, not a UUID
    await users.create(UsageLogCreate(user_id=UID, operation="cv_parse"))  # type: ignore[arg-type]
    await users.update(UID, UsageLogCreate(user_id=UID, operation="cv_parse"))  # type: ignore[arg-type]
    await usage.create(UserCreate())  # type: ignore[arg-type]
    await usage.update(1, UserUpdate())  # type: ignore[arg-type]
    await users.create({"plan": "free"})  # type: ignore[arg-type]  # a dict is not a schema
    users_page: Sequence[ApiKey] = await users.get_multi()  # type: ignore[assignment]
    assert users_page is not None


# === the same, at run time ============================================================


async def test_the_inferred_types_are_also_what_the_code_really_returns() -> None:
    async with fresh_database() as database, database.session() as session:
        users = UserRepository(session)

        user = await users.create(UserCreate())

        assert isinstance(user, User) and isinstance(user.id, uuid.UUID)
        assert isinstance(await users.get(user.id), User) and await users.get(UID) is None
        assert all(isinstance(row, User) for row in await users.get_multi())
        assert isinstance(await users.count(), int) and isinstance(
            await users.delete(user.id), bool
        )


def test_the_concrete_repositories_declare_their_four_type_arguments() -> None:
    declared = {
        repository: get_args(get_original_bases(repository)[0])
        for repository in (UserRepository, ApiKeyRepository, UsageLogRepository)
    }

    assert declared == {
        UserRepository: (User, uuid.UUID, UserCreate, UserUpdate),
        ApiKeyRepository: (ApiKey, uuid.UUID, ApiKeyCreate, ApiKeyUpdate),
        UsageLogRepository: (UsageLog, int, UsageLogCreate, NoUpdate),
    }


# === asking mypy itself, from inside the test run =====================================

SNIPPET = """
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.repositories import ApiKeyRepository, UsageLogRepository, UserRepository
from app.schemas.accounts import ApiKeyCreate, UsageLogCreate, UserCreate


async def f(session: AsyncSession, uid: uuid.UUID, key: ApiKeyCreate) -> None:
    users = UserRepository(session)
    reveal_type(await users.get(uid))
    reveal_type(await users.get_multi())
    reveal_type(await users.create(UserCreate()))
    reveal_type(await UsageLogRepository(session).get(1))
    reveal_type(await ApiKeyRepository(session).create(key))
    await users.get(1)
    await users.create(UsageLogCreate(user_id=uid, operation="cv_parse"))
    await UsageLogRepository(session).get(uid)
"""


@pytest.fixture(scope="module")
def mypy_output(tmp_path_factory: pytest.TempPathFactory) -> str:
    folder = tmp_path_factory.mktemp("mypy")
    snippet = folder / "snippet.py"
    snippet.write_text(SNIPPET, encoding="utf-8")
    stdout, _, _ = mypy_api.run(
        [
            "--config-file", str(ROOT / "pyproject.toml"),
            "--cache-dir", str(folder / "cache"),
            "--no-error-summary",
            str(snippet),
        ]
    )  # fmt: skip
    return stdout


def test_mypy_infers_the_model_a_repository_returns(mypy_output: str) -> None:
    revealed = re.findall(r'note: Revealed type is "([^"]+)"', mypy_output)

    assert revealed == [
        "app.db.models.User | None",
        "typing.Sequence[app.db.models.User]",
        "app.db.models.User",
        "app.db.models.UsageLog | None",
        "app.db.models.ApiKey",
    ]


def test_mypy_rejects_a_key_or_a_schema_of_the_wrong_kind(mypy_output: str) -> None:
    errors = [line for line in mypy_output.splitlines() if ": error:" in line]

    assert len(errors) == 3, mypy_output
    assert 'of "BaseRepository" has incompatible type "int"; expected "UUID"' in errors[0]
    assert 'has incompatible type "UsageLogCreate"; expected "UserCreate"' in errors[1]
    assert 'has incompatible type "UUID"; expected "int"' in errors[2]
