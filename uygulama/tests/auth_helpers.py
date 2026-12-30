"""Shared pieces of the authentication tests: a clock, a key, and a service on a real database."""

import re
import uuid
from datetime import datetime, timedelta, timezone

from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import DEFAULT_PRIVACY_POLICY_VERSION
from app.core.security import PasswordHasher, TokenConfig, TokenManager
from app.db.repositories import UserRepository
from app.schemas.accounts import BCRYPT_HASH, UserCreate
from app.schemas.auth import RegisterRequest, SignUpRequest
from app.services.auth import AuthService

KEY = "k3Jx9Qm2Lp7Vn4Rt8Yb1Cw6Hd5Sg0Fa-zXcVbNm_QwErTyUiOpAsDfGhJkLzXcVZ"  # 64 characters
START = datetime(2026, 10, 1, 12, 0, 0, tzinfo=timezone.utc)
PASSWORD = "correct horse battery staple"
POLICY = DEFAULT_PRIVACY_POLICY_VERSION  # the version in force (the default setting)
HASH_SHAPE = re.compile(BCRYPT_HASH)


class Clock:
    """A clock the test moves by hand."""

    def __init__(self, start: datetime = START) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


class CountingHasher(PasswordHasher):
    """A real hasher that counts what it is asked to do."""

    def __init__(self, rounds: int = 4) -> None:
        super().__init__(rounds)
        self.hashed = 0
        self.checked = 0
        self.unknown = 0

    def hash(self, password: str) -> str:
        self.hashed += 1
        return super().hash(password)

    def verify(self, password: str, password_hash: str) -> bool:
        self.checked += 1
        return super().verify(password, password_hash)

    async def verify_unknown(self, password: str) -> None:
        self.unknown += 1
        await super().verify_unknown(password)


def token_config(minutes: int = 30) -> TokenConfig:
    return TokenConfig(
        secret=SecretStr(KEY),
        algorithm="HS256",
        expires_minutes=minutes,
        issuer="cookiez-api",
        audience="cookiez-clients",
    )


def build_service(
    session: AsyncSession,
    clock: Clock | None = None,
    *,
    hasher: PasswordHasher | None = None,
    registration_enabled: bool = True,
    minutes: int = 30,
    users: UserRepository | None = None,
    policy_version: str = POLICY,
) -> tuple[AuthService, UserRepository]:
    clock = clock or Clock()
    users = users or UserRepository(session)
    service = AuthService(
        users,
        hasher or CountingHasher(),
        TokenManager(token_config(minutes), clock=clock),
        policy_version=policy_version,
        registration_enabled=registration_enabled,
        clock=clock,
    )
    return service, users


def registration(username: str = "ayse", password: str = PASSWORD) -> RegisterRequest:
    return RegisterRequest(username=username, password=SecretStr(password))


def signup(
    username: str = "ayse", password: str = PASSWORD, version: str = POLICY
) -> SignUpRequest:
    return SignUpRequest(
        username=username, password=SecretStr(password), consent_policy_version=version
    )


async def api_key_only_account(users: UserRepository) -> uuid.UUID:
    """An account without a user name or a password (it only uses API keys)."""
    return (await users.create(UserCreate())).id
