"""Data contracts of the account tables: what may be written, and what is read back.

These are the *Create*, *Update* and *Read* schemas of the repositories (card S5-2). They are
checked when they are built, before the database is involved, so the repositories hold no
validation. They carry what the tables carry and nothing else: an id, a plan, a quota, a key hash,
usage numbers. No name, no e-mail, nothing of a candidate (zero data retention).
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.config import POLICY_VERSION_PATTERN
from app.core.usage import UsageOperation

SHA256_HEX = r"^[0-9a-f]{64}$"
# A user name is a handle: lowercase letters, digits, dots, dashes and underscores, 3 to 32 long,
# and never an "@" (an e-mail address has no place in the database).
USERNAME_PATTERN = r"^[a-z0-9][a-z0-9._-]{2,31}$"
# What a repository accepts as a password: a bcrypt hash and nothing else ("$2b$12$" and 53
# characters). A plain password cannot get past this, so it cannot be stored by mistake.
BCRYPT_HASH = r"^\$2[aby]\$(0[4-9]|[12][0-9]|3[01])\$[./A-Za-z0-9]{53}$"
DEFAULT_MONTHLY_TOKEN_QUOTA = 100_000
# Review issue #8: everyone is a user; an admin also runs the service (never sees a CV).
Role = Literal["user", "admin"]


class _Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class _Read(BaseModel):
    """A row as the business code sees it: plain data, no database object."""

    model_config = ConfigDict(extra="forbid", frozen=True, from_attributes=True)


# --- accounts ---------------------------------------------------------------------------------


class UserCreate(_Schema):
    plan: str = Field(default="free", min_length=1, max_length=32, pattern=r"^[a-z][a-z0-9_]*$")
    monthly_token_quota: int = Field(default=DEFAULT_MONTHLY_TOKEN_QUOTA, ge=0)
    is_active: bool = True
    role: Role = "user"
    # Credentials are optional (an account may only use API keys) and come together.
    username: str | None = Field(default=None, pattern=USERNAME_PATTERN)
    password_hash: str | None = Field(default=None, pattern=BCRYPT_HASH)
    password_changed_at: datetime | None = None
    # A sign-in by e-mail or Google: the HMAC of the address, and when it was proved.
    login_hash: str | None = Field(default=None, pattern=SHA256_HEX)
    identity_verified_at: datetime | None = None
    # Consent (card S5-7): the version of the policy and when it was accepted, together.
    consent_policy_version: str | None = Field(default=None, pattern=POLICY_VERSION_PATTERN)
    consent_timestamp: datetime | None = None

    @model_validator(mode="after")
    def _credentials_come_together(self) -> "UserCreate":
        if (self.username is None) != (self.password_hash is None):
            raise ValueError("a user name and a password hash come together or not at all")
        return self

    @model_validator(mode="after")
    def _consent_comes_together(self) -> "UserCreate":
        if (self.consent_policy_version is None) != (self.consent_timestamp is None):
            raise ValueError("a policy version and its time come together or not at all")
        return self


class UserUpdate(_Schema):
    """Only the fields that are given change (an absent field keeps its value)."""

    plan: str = Field(default="free", min_length=1, max_length=32, pattern=r"^[a-z][a-z0-9_]*$")
    monthly_token_quota: int = Field(default=0, ge=0)
    is_active: bool = True
    role: Role = "user"
    password_hash: str = Field(default="", pattern=BCRYPT_HASH)
    password_changed_at: datetime = Field(default=datetime.min)
    identity_verified_at: datetime = Field(default=datetime.min)
    consent_policy_version: str = Field(default="unset", pattern=POLICY_VERSION_PATTERN)
    consent_timestamp: datetime = Field(default=datetime.min)

    @field_validator(
        "plan",
        "monthly_token_quota",
        "is_active",
        "role",
        "password_hash",
        "password_changed_at",
        "identity_verified_at",
        "consent_policy_version",
        "consent_timestamp",
        mode="before",
    )
    @classmethod
    def _not_null(cls, value: object) -> object:
        """A column that cannot be null cannot be set to null: leave the field out instead."""
        if value is None:
            raise ValueError("cannot be null: leave the field out to keep its value")
        return value

    @model_validator(mode="after")
    def _consent_comes_together(self) -> "UserUpdate":
        given = {"consent_policy_version", "consent_timestamp"} & self.model_fields_set
        if given and len(given) != 2:
            raise ValueError("a policy version and its time are changed together")
        return self


class UserRead(_Read):
    """An account as it is shown: never with its password hash."""

    id: uuid.UUID
    username: str | None
    plan: str
    monthly_token_quota: int
    is_active: bool
    role: Role = "user"
    consent_policy_version: str | None
    consent_timestamp: datetime | None
    created_at: datetime
    updated_at: datetime


# --- API keys -----------------------------------------------------------------------------------


class ApiKeyCreate(_Schema):
    """A key is stored by its hash: the key itself never reaches this layer."""

    user_id: uuid.UUID
    key_prefix: str = Field(min_length=1, max_length=12)
    key_hash: str = Field(pattern=SHA256_HEX)
    label: str | None = Field(default=None, max_length=64)
    expires_at: datetime | None = None


class ApiKeyUpdate(_Schema):
    label: str | None = Field(default=None, max_length=64)
    last_used_at: datetime | None = None
    expires_at: datetime | None = None
    revoked_at: datetime | None = None


class ApiKeyRead(_Read):
    id: uuid.UUID
    user_id: uuid.UUID
    key_prefix: str
    label: str | None
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime | None
    revoked_at: datetime | None


# --- usage ---------------------------------------------------------------------------------------


class UsageLogCreate(_Schema):
    """What one operation cost. There is no field for what was sent or what came back."""

    user_id: uuid.UUID
    operation: UsageOperation
    api_key_id: uuid.UUID | None = None
    model: str | None = Field(default=None, max_length=64)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    duration_ms: int = Field(default=0, ge=0)
    success: bool = True
    error_code: str | None = Field(default=None, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")


class VaultItemWrite(_Schema):
    """One sealed item of the vault (the blob is opaque to the database)."""

    user_id: uuid.UUID
    kind: Literal["profile", "alert", "contact", "jobs", "evidence"]
    sealed: bytes
    due_at: datetime | None = None


class NoUpdate(_Schema):
    """The update schema of a table that is never updated (a usage log is append-only)."""


class UsageLogRead(_Read):
    id: int
    user_id: uuid.UUID
    api_key_id: uuid.UUID | None
    operation: str
    model: str | None
    input_tokens: int
    output_tokens: int
    duration_ms: int
    success: bool
    error_code: str | None
    created_at: datetime


class UsageSummary(BaseModel):
    """Tokens used in a period against the quota of the account."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    user_id: uuid.UUID
    period_start: datetime
    period_end: datetime
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    tokens_used: int = Field(ge=0)
    monthly_token_quota: int = Field(ge=0)
    tokens_remaining: int = Field(ge=0)
    over_quota: bool
