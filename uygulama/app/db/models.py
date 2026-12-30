"""The tables of the application: accounts, API keys, quotas, usage numbers, and the vault.

**Zero data retention, with one door that the person opens.** By default the database never holds
what a candidate gives the application or what the application makes of it: no CV text, no parsed
CV, no job posting, no match, no score, no cover letter, no contact detail. There is not even a
place for them: ``users``, ``api_keys`` and ``usage_logs`` have no e-mail, name or phone column, no
free text and no JSON, and :mod:`app.db.audit` (run by the tests and by every migration) refuses a
schema that grows one.

The only exception is ``vault_items`` (decided by the project, written in the audit): what a person
**chose to keep in their own account** (their CV, one job alert), as an opaque *sealed* blob
(Fernet, the key is in the settings, never in the database), one row per account and kind, deleted
with the account or by the person at any time. Its only readable column besides the ids is
``due_at``, the moment an alert is next searched.

An account is therefore an opaque id with a plan and a quota. It can sign in with an API key, of
which only a SHA-256 hash is stored (the key itself is shown once and never kept), and, since card
S5-3, with a **user name and a password**: the user name is a pseudonymous handle (no ``@``: an
e-mail address cannot be stored, the database refuses it), and of the password only a bcrypt hash
is kept. Both are optional: an account that only uses API keys has neither.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    Uuid,
    false,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.usage import USAGE_OPERATIONS

# A placeholder for the quota of a new account (tokens per month); the plans of a later card decide.
DEFAULT_MONTHLY_TOKEN_QUOTA = 100_000

_TIMESTAMP = DateTime(timezone=True)


class User(Base):
    """An account: an opaque id, a plan, a quota, and optionally a handle and a password hash."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("monthly_token_quota >= 0", name="monthly_token_quota_non_negative"),
        # A handle, not an address: at least 3 characters, and no "@" (so never an e-mail).
        CheckConstraint(
            "username IS NULL OR (length(username) >= 3 AND username NOT LIKE '%@%')",
            name="username_is_a_handle",
        ),
        # What is stored of a password is a hash ("$2b$12$..."): never a short or plain text.
        CheckConstraint(
            "password_hash IS NULL OR (password_hash LIKE '$%' AND length(password_hash) >= 50)",
            name="password_hash_is_a_hash",
        ),
        # A user name without a password, or a password without a user name, cannot sign in.
        CheckConstraint(
            "(username IS NULL AND password_hash IS NULL) OR "
            "(username IS NOT NULL AND password_hash IS NOT NULL)",
            name="credentials_come_together",
        ),
        # Consent (card S5-7): the version of the policy and the moment it was accepted, together.
        CheckConstraint(
            "(consent_policy_version IS NULL AND consent_timestamp IS NULL) OR "
            "(consent_policy_version IS NOT NULL AND consent_timestamp IS NOT NULL)",
            name="consent_comes_together",
        ),
        # Roles (review issue #8): everyone is a user; admins run the service (never see a CV).
        CheckConstraint("role IN ('user', 'admin')", name="role_is_known"),
        # Career status (F3): the person's own statement, one of five words or nothing.
        CheckConstraint(
            "career_status IS NULL OR career_status IN "
            "('seeking', 'applied', 'interviewing', 'hired', 'paused')",
            name="career_status_is_known",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    plan: Mapped[str] = mapped_column(
        String(32), nullable=False, default="free", server_default="free"
    )
    monthly_token_quota: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        default=DEFAULT_MONTHLY_TOKEN_QUOTA,
        server_default=str(DEFAULT_MONTHLY_TOKEN_QUOTA),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    role: Mapped[str] = mapped_column(
        String(16), nullable=False, default="user", server_default="user"
    )
    username: Mapped[str | None] = mapped_column(String(32), nullable=True, unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # An account that signs in with an e-mail address (or Google) is found by this HMAC of the
    # address; the address itself is sealed in the vault (kind "contact"), never a column.
    login_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    # When the person proved the address (an e-mail link, or Google). Empty for user-name accounts.
    identity_verified_at: Mapped[datetime | None] = mapped_column(_TIMESTAMP, nullable=True)
    # Tokens made before this moment are no longer valid (a password change signs everything out).
    password_changed_at: Mapped[datetime | None] = mapped_column(_TIMESTAMP, nullable=True)
    # The version of the Privacy Policy / Terms the user accepted, and when (UTC). Both empty: no
    # consent on record (an account opened by an operator, or one from before consent existed).
    consent_policy_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    consent_timestamp: Mapped[datetime | None] = mapped_column(_TIMESTAMP, nullable=True)
    # Marketing messages (E7): off by default, apart from the consent above; when it last changed.
    marketing_opt_in: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    marketing_changed_at: Mapped[datetime | None] = mapped_column(_TIMESTAMP, nullable=True)
    # Where the person says they are in the search (F3); a statement, kept after consent withdrawal.
    career_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    career_changed_at: Mapped[datetime | None] = mapped_column(_TIMESTAMP, nullable=True)
    # When the person finished the introduction of the panel (UTC); empty: it is shown once.
    onboarding_done_at: Mapped[datetime | None] = mapped_column(_TIMESTAMP, nullable=True)
    # The id the CRM gave this account (F5); not a UUID, never mixed with ``id``.
    crm_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        _TIMESTAMP, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        _TIMESTAMP, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    api_keys: Mapped[list["ApiKey"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    usage_logs: Mapped[list["UsageLog"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    vault_items: Mapped[list["VaultItem"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )


class ApiKey(Base):
    """A way for an account to sign in. Only the hash of the key is stored, never the key."""

    __tablename__ = "api_keys"
    __table_args__ = (
        CheckConstraint("length(key_hash) = 64", name="key_hash_is_sha256_hex"),
        Index("ix_api_keys_key_prefix", "key_prefix"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # The first characters of the key (to find the row and to show "sk-ab12..." to its owner).
    key_prefix: Mapped[str] = mapped_column(String(12), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    # A short name the owner gives the key ("laptop"). Not for personal data.
    label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        _TIMESTAMP, nullable=False, server_default=func.now()
    )
    last_used_at: Mapped[datetime | None] = mapped_column(_TIMESTAMP, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(_TIMESTAMP, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(_TIMESTAMP, nullable=True)

    user: Mapped[User] = relationship(back_populates="api_keys")


class UsageLog(Base):
    """What one operation cost: tokens and time, never what was sent or what came back."""

    __tablename__ = "usage_logs"
    __table_args__ = (
        CheckConstraint(
            "operation IN (" + ", ".join(f"'{name}'" for name in USAGE_OPERATIONS) + ")",
            name="operation_is_known",
        ),
        CheckConstraint("input_tokens >= 0", name="input_tokens_non_negative"),
        CheckConstraint("output_tokens >= 0", name="output_tokens_non_negative"),
        CheckConstraint("duration_ms >= 0", name="duration_ms_non_negative"),
        Index("ix_usage_logs_user_id_created_at", "user_id", "created_at"),
        # The retention job finds old rows by their age alone (card S5-7).
        Index("ix_usage_logs_created_at", "created_at"),
    )

    # BIGINT on PostgreSQL; SQLite only auto-numbers a column that is declared INTEGER.
    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    api_key_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("api_keys.id", ondelete="SET NULL"), nullable=True
    )
    operation: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    input_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    output_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    success: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    # The stable code of an application error (``llm_unavailable``), never its message.
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        _TIMESTAMP, nullable=False, server_default=func.now()
    )

    user: Mapped[User] = relationship(back_populates="usage_logs")


VAULT_KINDS = ("profile", "alert", "contact", "jobs", "evidence")
# What the explicit consent covers: taken back, these go; the contact (the way to sign in) stays.
CV_DATA_KINDS = ("evidence", "profile", "jobs", "alert")


class VaultItem(Base):
    """Something the person chose to keep in their account, sealed. One row per account and kind."""

    __tablename__ = "vault_items"
    __table_args__ = (
        UniqueConstraint("user_id", "kind", name="uq_vault_items_one_item_per_kind"),
        CheckConstraint(
            "kind IN (" + ", ".join(f"'{kind}'" for kind in VAULT_KINDS) + ")",
            name="kind_is_known",
        ),
        # The nightly run finds the alerts that are due by this alone.
        Index("ix_vault_items_kind_due_at", "kind", "due_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    # Fernet token: what the person saved, unreadable without the key of the settings.
    sealed: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    # For an alert: when it is next searched (empty: switched off). Not personal.
    due_at: Mapped[datetime | None] = mapped_column(_TIMESTAMP, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        _TIMESTAMP, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        _TIMESTAMP, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    user: Mapped[User] = relationship(back_populates="vault_items")


class CrmOutbox(Base):
    """An event waiting to be sent to the CRM (F5): the body sealed, the rest only numbers and ids.

    ``user_id`` has no foreign key on purpose: the ``erase`` row must outlive the account (C5).
    """

    __tablename__ = "crm_outbox"
    __table_args__ = (
        CheckConstraint(
            "action IN ('activity', 'consent', 'career', 'erase')",
            name="action_is_known",
        ),
        CheckConstraint("attempts >= 0", name="attempts_non_negative"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    event_id: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    # Fernet token of the frozen body (VAULT_KEY): the audit allows this one binary column.
    sealed: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(_TIMESTAMP, nullable=False, index=True)
    occurred_at: Mapped[datetime] = mapped_column(_TIMESTAMP, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        _TIMESTAMP, nullable=False, server_default=func.now()
    )
    # A short code such as ``http_503`` or ``unreachable``: never a message or a body.
    last_error: Mapped[str | None] = mapped_column(String(32), nullable=True)
