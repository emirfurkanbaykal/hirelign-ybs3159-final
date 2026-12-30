"""Erasing an account: the right to be forgotten (KVKK art. 7 and 11, GDPR art. 17).

The service decides *what* happens; the repository does the deleting. It imports no SQLAlchemy and
no web framework.

What it guarantees (and the tests check):

* The erasure is a **hard delete** of the account and of everything that is tied to it (its API
  keys and its usage logs). Nothing is switched off, hidden or kept "for later".
* It is one unit of work: all of it is committed, or none of it. A failure leaves the account as
  it was and says so (a 5xx), it never half-erases.
* Who is erased is decided by the caller from the token, never from a value the client sends: the
  method takes the id of the account that is signed in and has no other form.
* The log line of an erasure holds counts only. It does not repeat the id of the account that no
  longer exists, so the erasure leaves no new trace of the person.
"""

import logging
import uuid
from datetime import datetime, timezone

from app.core.exceptions import NotAuthenticatedError
from app.db.repositories import UserRepository
from app.services.crm.outbox import CrmOutboxWriter

logger = logging.getLogger(__name__)


class AccountService:
    """What the owner of an account may do with it."""

    def __init__(self, users: UserRepository, *, outbox: CrmOutboxWriter | None = None) -> None:
        self._users = users
        self._outbox = outbox

    async def set_career(
        self, user_id: uuid.UUID, status: str | None, now: datetime
    ) -> tuple[str | None, datetime | None]:
        """Keep the person's own job-search statement (``None`` takes it back).

        The value is never logged. With the CRM on, a change is queued in the outbox (F5).

        Raises:
            NotAuthenticatedError: The account is gone.
        """
        kept = await self._users.set_career(user_id, status, now)
        if kept is None:
            raise NotAuthenticatedError
        if self._outbox is not None:
            await self._outbox.add_career(user_id, status)
        await self._users.commit()
        logger.info("career_changed user_id=%s", user_id)
        return kept

    async def finish_onboarding(self, user_id: uuid.UUID, now: datetime) -> datetime:
        """Remember that the introduction was finished; a second call keeps the first date.

        Raises:
            NotAuthenticatedError: The account is gone.
        """
        kept = await self._users.finish_onboarding(user_id, now)
        if kept is None:
            raise NotAuthenticatedError
        await self._users.commit()
        return kept if kept.tzinfo else kept.replace(tzinfo=timezone.utc)  # SQLite drops the zone

    async def delete_account(self, user_id: uuid.UUID) -> None:
        """Permanently remove the account, its API keys and its usage logs.

        Raises:
            NotAuthenticatedError: The account is already gone (an erasure that ran at the same
                moment): the token no longer belongs to anyone.
            DatabaseOperationError: The database could not do it. Nothing was removed.
        """
        pending = 0
        if self._outbox is not None:
            pending = await self._outbox.erase_account(user_id)
        elif await self._users.crm_ref_of(user_id) is not None:
            # No vault key, so no sealed erase row can be written: say it, the CRM keeps the person.
            logger.warning("crm_erase_unsealable reason=no_vault_key")
        report = await self._users.erase(user_id)
        if report is None:
            logger.warning("account_erasure_refused reason=no_such_user")
            raise NotAuthenticatedError
        await self._users.commit()
        crm = f" crm_pending={pending}" if self._outbox is not None else ""
        logger.info(
            "account_erased api_keys=%d usage_logs=%d%s", report.api_keys, report.usage_logs, crm
        )
