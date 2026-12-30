"""Accounts."""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DatabaseOperationError
from app.db.models import CV_DATA_KINDS, ApiKey, UsageLog, User, VaultItem
from app.db.repositories.base import DEFAULT_PAGE_SIZE, BaseRepository
from app.schemas.accounts import UserCreate, UserUpdate

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ErasureReport:
    """What an erasure removed besides the account itself (counts, nothing that identifies)."""

    api_keys: int
    usage_logs: int
    vault_items: int = 0


class UserRepository(BaseRepository[User, uuid.UUID, UserCreate, UserUpdate]):
    """Create, read, change and delete accounts."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(User, session)

    async def get_by_username(self, username: str) -> User | None:
        """The account with this user name (as stored: lowercase), or ``None``."""
        statement = select(User).where(User.username == username)
        return await self._one_or_none(statement, "get_by_username")

    async def get_by_login_hash(self, login_hash: str) -> User | None:
        """The account found by the HMAC of its e-mail address, or ``None``."""
        statement = select(User).where(User.login_hash == login_hash)
        return await self._one_or_none(statement, "get_by_login_hash")

    async def clear_credentials(self, id: uuid.UUID, now: datetime) -> bool:
        """Remove the user name and password of an account (flushed, not committed).

        Used when someone proves an address that an unverified sign-up had claimed: whoever made
        that sign-up must not keep a password to the account. Every earlier token stops working.
        """

        async def work() -> bool:
            user = await self._session.get(User, id)
            if user is None:
                return False
            user.username = None
            user.password_hash = None
            user.password_changed_at = now
            await self._session.flush()
            return True

        return await self._guard("clear_credentials", work)

    async def set_marketing(self, id: uuid.UUID, allow: bool, now: datetime) -> bool:
        """Switch the marketing choice (flushed, not committed); the consent is not touched."""

        async def work() -> bool:
            user = await self._session.get(User, id)
            if user is None:
                return False
            user.marketing_opt_in = allow
            user.marketing_changed_at = now
            await self._session.flush()
            return True

        return await self._guard("set_marketing", work)

    async def crm_ref_of(self, user_id: uuid.UUID) -> str | None:
        """The id the CRM gave this account, or ``None`` (none yet, or no such account)."""

        async def work() -> str | None:
            return (
                await self._session.execute(select(User.crm_ref).where(User.id == user_id))
            ).scalar_one_or_none()

        return await self._guard("crm_ref_of", work)

    async def set_crm_ref(self, user_id: uuid.UUID, ref: str | None) -> bool:
        """Remember (or clear) the CRM's id for this account (flushed, not committed)."""

        async def work() -> bool:
            user = await self._session.get(User, user_id)
            if user is None:
                return False
            user.crm_ref = ref
            await self._session.flush()
            return True

        return await self._guard("set_crm_ref", work)

    async def set_career(
        self, id: uuid.UUID, status: str | None, now: datetime
    ) -> tuple[str | None, datetime | None] | None:
        """Declare the career status (flushed, not committed); the same value is no change.

        Returns the status and its date, or ``None`` when the account does not exist.
        """

        async def work() -> tuple[str | None, datetime | None] | None:
            user = await self._session.get(User, id)
            if user is None:
                return None
            if user.career_status != status or user.career_changed_at is None and status is None:
                user.career_status = status
                user.career_changed_at = now
                await self._session.flush()
            return user.career_status, user.career_changed_at

        return await self._guard("set_career", work)

    async def finish_onboarding(self, id: uuid.UUID, now: datetime) -> datetime | None:
        """Date the introduction (flushed, not committed); the first date stays.

        Returns the date kept, or ``None`` when the account does not exist.
        """

        async def work() -> datetime | None:
            user = await self._session.get(User, id)
            if user is None:
                return None
            if user.onboarding_done_at is None:
                user.onboarding_done_at = now
                await self._session.flush()
            return user.onboarding_done_at

        return await self._guard("finish_onboarding", work)

    async def accept_consent(
        self, id: uuid.UUID, version: str, now: datetime, marketing: bool | None
    ) -> bool:
        """Record the consent and, if given and changed, the marketing choice (flushed only)."""

        async def work() -> bool:
            user = await self._session.get(User, id)
            if user is None:
                return False
            user.consent_policy_version = version
            user.consent_timestamp = now
            if marketing is not None and user.marketing_opt_in != marketing:
                user.marketing_opt_in = marketing
                user.marketing_changed_at = now
            await self._session.flush()
            return True

        return await self._guard("accept_consent", work)

    async def withdraw_consent(self, id: uuid.UUID) -> bool:
        """Take the explicit consent back (flushed, not committed): one unit of work.

        Empties the consent version and time and deletes the CV-data vault rows. The other
        rows (the contact) and the marketing choice stay.
        """

        async def work() -> bool:
            user = await self._session.get(User, id)
            if user is None:
                return False
            user.consent_policy_version = None
            user.consent_timestamp = None
            await self._session.execute(
                delete(VaultItem).where(VaultItem.user_id == id, VaultItem.kind.in_(CV_DATA_KINDS))
            )
            await self._session.flush()
            return True

        return await self._guard("withdraw_consent", work)

    async def list_active(
        self, *, offset: int = 0, limit: int = DEFAULT_PAGE_SIZE
    ) -> Sequence[User]:
        """The accounts that are switched on, in primary-key order."""
        self._check_page(offset, limit)
        statement = (
            select(User)
            .where(User.is_active.is_(True))
            .order_by(User.id)
            .offset(offset)
            .limit(limit)
        )
        return await self._all(statement, "list_active")

    async def count_active(self) -> int:
        """How many accounts are switched on."""

        async def work() -> int:
            statement = select(func.count()).select_from(User).where(User.is_active.is_(True))
            return int((await self._session.execute(statement)).scalar_one())

        return await self._guard("count_active", work)

    async def erase(self, id: uuid.UUID) -> ErasureReport | None:
        """Hard-delete an account and everything tied to it (flushed, not committed).

        Removes the usage logs, the API keys and the account row itself (``DELETE FROM users``;
        never a flag), in that order. The children are deleted *explicitly*, so the erasure does
        not depend on the database enforcing ``ON DELETE CASCADE`` (SQLite only does when asked).
        Before returning it asks the database whether any row of the account is left, in any of the
        three tables, and refuses (rolling back) if there is.

        Returns:
            What was removed besides the account, or ``None`` if there is no such account.

        Raises:
            DatabaseOperationError: The database failed, or something of the account would have
                been left behind. Nothing is removed.
        """

        async def work() -> ErasureReport | None:
            vault = await self._session.execute(delete(VaultItem).where(VaultItem.user_id == id))
            logs = await self._session.execute(delete(UsageLog).where(UsageLog.user_id == id))
            keys = await self._session.execute(delete(ApiKey).where(ApiKey.user_id == id))
            account = await self._session.execute(delete(User).where(User.id == id))
            if cast("CursorResult[Any]", account).rowcount == 0:
                await self._session.rollback()
                return None
            await self._session.flush()
            if await self._rows_left(id):
                await self._session.rollback()
                logger.error("account_erasure_incomplete repository=UserRepository")
                raise DatabaseOperationError("The account could not be erased completely")
            return ErasureReport(
                api_keys=cast("CursorResult[Any]", keys).rowcount,
                usage_logs=cast("CursorResult[Any]", logs).rowcount,
                vault_items=cast("CursorResult[Any]", vault).rowcount,
            )

        return await self._guard("erase", work)

    async def _rows_left(self, id: uuid.UUID) -> int:
        """How many rows still belong to this account, counted by the database itself."""
        total = 0
        for model, column in (
            (User, User.id),
            (ApiKey, ApiKey.user_id),
            (UsageLog, UsageLog.user_id),
            (VaultItem, VaultItem.user_id),
        ):
            statement = select(func.count()).select_from(model).where(column == id)
            total += int((await self._session.execute(statement)).scalar_one())
        return total
