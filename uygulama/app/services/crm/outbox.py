"""Writing the CRM outbox from the request path (F5, spec sections 2, 4 and 5).

The writer builds the frozen body, seals it and adds one row in the session of the request. The
caller commits it; an activity is added only after its usage log is committed, so a failed write
never costs the log. It never calls the CRM and never logs a
body. A body that cannot be built or sealed costs the event, not the request (``erase`` excepted:
an erasure must not be lost, so it raises).
"""

import json
import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from app.db.repositories import CrmOutboxRepository, UserRepository
from app.services.crm.events import (
    CRM_KINDS,
    AnalysisSummary,
    activity_body,
    activity_event_id,
    career_body,
    utc_seconds,
)
from app.services.vault.sealer import Sealer

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CrmOutboxWriter:
    """Adds sealed events to the outbox. Exists only when the CRM is switched on.

    ``send_occurred_at`` also reaches the consent and career bodies; CRM v6 refuses the field in
    all of them, so the setting stays off (E129).

    ``enabled=False`` (the CRM is switched off now, but the key is there) keeps only the erasure:
    an account the CRM already knows must still be erased from it later (K4 BV-05).
    """

    def __init__(
        self,
        outbox: CrmOutboxRepository,
        users: UserRepository,
        sealer: Sealer,
        *,
        policy_version: str,
        send_occurred_at: bool = False,
        enabled: bool = True,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._outbox = outbox
        self._users = users
        self._sealer = sealer
        self._policy_version = policy_version
        self._send_occurred_at = send_occurred_at
        self._enabled = enabled
        self._clock = clock

    async def _has_consent(self, user_id: uuid.UUID) -> bool:
        user = await self._users.get(user_id)
        return user is not None and user.consent_policy_version == self._policy_version

    async def _put(
        self,
        user_id: uuid.UUID,
        action: str,
        event_id: str,
        body: dict[str, Any],
        moment: datetime,
        *,
        swallow: bool = True,
    ) -> bool:
        try:
            sealed = self._sealer.seal(json.dumps(
                    body, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ).encode("utf-8"))
        except Exception as error:
            if not swallow:
                raise
            logger.error("crm_outbox_write_failed error_type=%s", type(error).__name__)
            return False
        await self._outbox.add(
            event_id=event_id,
            user_id=user_id,
            action=action,
            sealed=sealed,
            occurred_at=moment,
            next_attempt_at=moment,
        )
        return True

    async def add_activity(
        self,
        *,
        user_id: uuid.UUID,
        usage_log_id: int,
        operation: str,
        success: bool,
        ms: int,
        tokens: int,
        source: str | None,
        summary: AnalysisSummary | None,
    ) -> bool:
        """One activity row for a usage log (flushed, not committed); ``False`` if none."""
        kind = CRM_KINDS.get(operation)
        if not self._enabled or kind is None or not await self._has_consent(user_id):
            return False
        moment = self._clock()
        try:
            event_id = activity_event_id(user_id, usage_log_id)
            body = activity_body(
                event_id=event_id,
                kind=kind,
                success=success,
                ms=ms,
                tokens=tokens,
                source=source or None,
                summary=summary,
                occurred_at=moment,
                send_occurred_at=self._send_occurred_at,
            )
        except Exception as error:
            logger.error("crm_outbox_write_failed error_type=%s", type(error).__name__)
            return False
        return await self._put(user_id, "activity", event_id, body, moment)

    async def add_consent(self, user_id: uuid.UUID, allow: bool) -> bool:
        """The marketing choice changed (flushed, not committed).

        A "no" needs no consent: taking a permission back must always reach the CRM (E7).
        """
        if not self._enabled or (allow and not await self._has_consent(user_id)):
            return False
        moment = self._clock()
        body: dict[str, Any] = {"allow": allow}
        if self._send_occurred_at:
            body["occurred_at"] = utc_seconds(moment)
        return await self._put(user_id, "consent", self._event_id("consent", user_id, moment),
                               body, moment)

    async def add_career(self, user_id: uuid.UUID, status: str | None) -> bool:
        """The career statement changed; taking it back has no CRM value, so no row."""
        built = career_body(status)
        if not self._enabled or built is None or not await self._has_consent(user_id):
            return False
        moment = self._clock()
        body: dict[str, Any] = dict(built)
        if self._send_occurred_at:
            body["occurred_at"] = utc_seconds(moment)
        return await self._put(user_id, "career", self._event_id("career", user_id, moment),
                               body, moment)

    async def forget_on_withdrawal(self, user_id: uuid.UUID) -> int:
        """The explicit consent is taken back: drop every waiting row except ``erase`` and the
        marketing "no" (flushed, not committed). Returns how many were dropped."""
        dropped = 0
        for row in await self._outbox.rows_of(user_id):
            if row.action == "erase" or (row.action == "consent" and self._is_no(row.sealed)):
                continue
            if await self._outbox.delete(row.id):
                dropped += 1
        return dropped

    def _is_no(self, sealed: bytes) -> bool:
        try:
            body = json.loads(self._sealer.unseal(sealed))
        except Exception:  # an unreadable row cannot be a withdrawal we can prove
            return False
        return isinstance(body, dict) and body.get("allow") is False

    async def erase_account(self, user_id: uuid.UUID) -> int:
        """Before an account is deleted: drop its waiting rows and, if the CRM may know it, write
        one ``erase`` row (flushed, not committed). Returns how many rows were waiting."""
        pending = await self._outbox.pending_for(user_id)
        ref = await self._users.crm_ref_of(user_id)
        await self._outbox.forget_user(user_id)
        if ref is not None or pending > 0:
            moment = self._clock()
            await self._put(
                user_id,
                "erase",
                self._event_id("erase", user_id, moment),
                {"external_id": str(user_id)},
                moment,
                swallow=False,
            )
        return pending

    @staticmethod
    def _event_id(action: str, user_id: uuid.UUID, moment: datetime) -> str:
        # A random part keeps two events of the same second apart (the id is unique, <= 80).
        return f"{action}:{user_id}:{int(moment.timestamp())}:{uuid.uuid4().hex[:12]}"[:80]
