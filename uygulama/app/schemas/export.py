"""A copy of everything the server keeps about one account (KVKK art. 11, GDPR art. 15 and 20).

Machine-readable (JSON) so that a person can read it and take it elsewhere. Secrets are never in
it: no password hash, no API key hash, no address digest. Those are not data *about* the person,
only ways to check a password or a key, and a copy of them would only help someone who steals it.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.cv import CV
from app.schemas.vault import AlertView, SavedJob


class ExportedAccount(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: uuid.UUID
    username: str | None
    email: str | None
    plan: str
    is_active: bool
    created_at: datetime
    identity_verified_at: datetime | None
    password_changed_at: datetime | None
    consent_policy_version: str | None
    consent_timestamp: datetime | None
    marketing_opt_in: bool = False
    marketing_changed_at: datetime | None = None
    career_status: str | None = None
    career_changed_at: datetime | None = None
    onboarding_done_at: datetime | None = None


class AccountProfile(ExportedAccount):
    """What the profile page shows: the account, and whether it has a password to change.

    ``has_password`` is ``False`` for an account made with Google (it signs in there only).
    ``email_readable`` is ``False`` when this server has no vault key to open the address.
    """

    has_password: bool
    email_readable: bool


class ExportedApiKey(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: uuid.UUID
    key_prefix: str
    label: str | None
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime | None
    revoked_at: datetime | None


class ExportedUsage(BaseModel):
    model_config = ConfigDict(frozen=True)

    created_at: datetime
    operation: str
    model: str | None
    input_tokens: int
    output_tokens: int
    duration_ms: int
    success: bool
    error_code: str | None


class DataExport(BaseModel):
    """Everything kept about the account of the token.

    Attributes:
        sealed_items_readable: ``False`` when this server has no vault key: the sealed items (the
            address, a saved CV, an alert) cannot be opened here, and their sections are empty.
        note: What the copy covers, in words.
    """

    model_config = ConfigDict(frozen=True)

    exported_at: datetime
    account: ExportedAccount
    api_keys: list[ExportedApiKey]
    usage_logs: list[ExportedUsage]
    saved_cv: CV | None
    job_alert: AlertView | None
    saved_jobs: list[SavedJob] = []
    sealed_items_readable: bool
    note: str
