"""The copy of an account's data (right of access and portability: KVKK art. 11, GDPR 15 and 20).

The service reads; it never writes and never logs what it read (only counts). The account is the
one of the token: the method takes the id of the signed-in user and has no other form.
"""

import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from app.core.exceptions import NotAuthenticatedError
from app.core.vault import (
    AlertNotFoundError,
    SavedCvNotFoundError,
    VaultNotConfiguredError,
    VaultUnreadableError,
)
from app.db.repositories import ApiKeyRepository, UsageLogRepository, UserRepository
from app.db.repositories.base import MAX_PAGE_SIZE
from app.schemas.cv import CV
from app.schemas.export import (
    AccountProfile,
    DataExport,
    ExportedAccount,
    ExportedApiKey,
    ExportedUsage,
)
from app.schemas.vault import AlertView
from app.services.vault import VaultService

logger = logging.getLogger(__name__)

NOTE = (
    "This is everything this service keeps about your account. The text of a CV or a job posting "
    "you analysed is not kept, so it is not here; a CV you chose to save is. Passwords and keys "
    "are stored only as one-way digests and are left out."
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AccountExporter:
    """Collects what is kept about one account."""

    def __init__(
        self,
        users: UserRepository,
        api_keys: ApiKeyRepository,
        usage: UsageLogRepository,
        vault: VaultService,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._users = users
        self._api_keys = api_keys
        self._usage = usage
        self._vault = vault
        self._clock = clock

    async def export(self, user_id: uuid.UUID) -> DataExport:
        """Everything kept about ``user_id``.

        Raises:
            NotAuthenticatedError: The account no longer exists.
        """
        user = await self._users.get(user_id)
        if user is None:
            raise NotAuthenticatedError
        keys = await self._api_keys.list_for_user(user_id)
        logs = await self._all_usage(user_id)
        email, cv, alert, readable = await self._sealed(user_id)
        jobs = (await self._vault.saved_jobs(user_id)).jobs if readable else []
        logger.info(
            "account_exported api_keys=%d usage_logs=%d saved_cv=%d alert=%d",
            len(keys),
            len(logs),
            int(cv is not None),
            int(alert is not None),
        )
        return DataExport(
            exported_at=self._clock(),
            account=ExportedAccount(
                id=user.id,
                # An account made with an e-mail address has a generated name it never sees.
                username=None if email else user.username,
                email=email,
                plan=user.plan,
                is_active=user.is_active,
                created_at=user.created_at,
                identity_verified_at=user.identity_verified_at,
                password_changed_at=user.password_changed_at,
                consent_policy_version=user.consent_policy_version,
                consent_timestamp=user.consent_timestamp,
                marketing_opt_in=user.marketing_opt_in,
                marketing_changed_at=user.marketing_changed_at,
                career_status=user.career_status,
                career_changed_at=user.career_changed_at,
                onboarding_done_at=user.onboarding_done_at,
            ),
            api_keys=[ExportedApiKey.model_validate(key, from_attributes=True) for key in keys],
            usage_logs=[ExportedUsage.model_validate(log, from_attributes=True) for log in logs],
            saved_cv=cv,
            job_alert=alert,
            saved_jobs=jobs,
            sealed_items_readable=readable,
            note=NOTE,
        )

    async def profile(self, user_id: uuid.UUID) -> AccountProfile:
        """The account of ``user_id`` for the profile page (no CV, no logs: only the account).

        Raises:
            NotAuthenticatedError: The account no longer exists.
        """
        user = await self._users.get(user_id)
        if user is None:
            raise NotAuthenticatedError
        try:
            email: str | None = await self._vault.load_contact(user_id)
            readable = True
        except (VaultNotConfiguredError, VaultUnreadableError):
            email, readable = None, False
        return AccountProfile(
            id=user.id,
            username=None if email or user.login_hash else user.username,
            email=email,
            plan=user.plan,
            is_active=user.is_active,
            created_at=user.created_at,
            identity_verified_at=user.identity_verified_at,
            password_changed_at=user.password_changed_at,
            consent_policy_version=user.consent_policy_version,
            consent_timestamp=user.consent_timestamp,
            marketing_opt_in=user.marketing_opt_in,
            marketing_changed_at=user.marketing_changed_at,
            career_status=user.career_status,
            career_changed_at=user.career_changed_at,
            onboarding_done_at=user.onboarding_done_at,
            has_password=user.password_hash is not None,
            email_readable=readable,
        )

    async def _all_usage(self, user_id: uuid.UUID) -> list[Any]:
        found: list[Any] = []
        while True:
            page = await self._usage.list_for_user(user_id, offset=len(found), limit=MAX_PAGE_SIZE)
            found.extend(page)
            if len(page) < MAX_PAGE_SIZE:
                return found

    async def _sealed(
        self, user_id: uuid.UUID
    ) -> tuple[str | None, CV | None, AlertView | None, bool]:
        """The address, the saved CV and the alert; all empty when they cannot be opened here."""
        try:
            email = await self._vault.load_contact(user_id)
            try:
                cv: CV | None = await self._vault.load_cv(user_id)
            except SavedCvNotFoundError:
                cv = None
            try:
                alert: AlertView | None = await self._vault.get_alert(user_id)
            except AlertNotFoundError:
                alert = None
        except (VaultNotConfiguredError, VaultUnreadableError):
            return None, None, None, False
        return email, cv, alert, True
