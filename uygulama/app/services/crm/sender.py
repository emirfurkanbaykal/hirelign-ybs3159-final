"""The CRM sender (F5, spec section 4.4): empties the outbox towards the CRM, one round at a time.

Logs carry counts, codes and row ids only: no body, no name, no key, no address.
"""

import asyncio
import json
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Protocol

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings
from app.core.database import Database
from app.db.repositories.crm_outbox import CrmOutboxRepository
from app.db.repositories.users import UserRepository
from app.db.repositories.vault import VaultRepository
from app.schemas.cv import CV
from app.services.crm.client import CrmTransport
from app.services.crm.events import crm_name

logger = logging.getLogger(__name__)

PREFIX = "/api/v1/engine"
_MAX_EXPONENT = 60


class CrmOutbox(Protocol):
    """What the sender reads of an outbox row (services never see the database model)."""

    @property
    def id(self) -> int: ...
    @property
    def user_id(self) -> uuid.UUID: ...
    @property
    def action(self) -> str: ...
    @property
    def attempts(self) -> int: ...
    @property
    def sealed(self) -> bytes: ...


Verdict = Literal["sent", "retry", "drop", "key", "stale"]


@dataclass
class CrmRound:
    """What one round did, in counts."""

    sent: int = 0
    retried: int = 0
    dropped: int = 0


@dataclass(frozen=True)
class _Outcome:
    verdict: Verdict
    code: str = ""
    body: Any = None


def _outcome(status: int | None, body: Any) -> _Outcome:
    if status is None:
        return _Outcome("retry", "unreachable")
    if 200 <= status < 300:
        return _Outcome("sent", body=body)
    if status == 404:
        return _Outcome("stale", "http_404")
    if status in (409, 422):
        return _Outcome("drop", f"http_{status}")
    if status in (401, 403):
        return _Outcome("key", f"http_{status}")
    return _Outcome("retry", f"http_{status}")


class CrmSender:
    """Sends the due rows: the candidate first, then the choice, the events and the erasure."""

    def __init__(
        self,
        database: Database,
        settings: Settings,
        transport: CrmTransport,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if settings.vault_key is None:
            raise ValueError("The CRM sender needs a VAULT_KEY (the outbox is sealed).")
        self._database = database
        self._settings = settings
        self._transport = transport
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._fernet = Fernet(settings.vault_key.get_secret_value().encode())
        self._named: dict[uuid.UUID, str] = {}  # the name each person was last sent with

    async def run_once(self) -> CrmRound:
        """One round. Rows of one person go in order; a failure holds back that person only."""
        report = CrmRound()
        now = self._clock()
        async with self._database.session() as session:
            rows: list[CrmOutbox] = list(
                await CrmOutboxRepository(session).due(now, self._settings.crm_batch_size)
            )
            session.expunge_all()
        order: dict[uuid.UUID, list[CrmOutbox]] = {}
        for row in rows:
            order.setdefault(row.user_id, []).append(row)
        stop = False
        for person_rows in order.values():
            if stop:
                break
            for row in person_rows:
                verdict = await self._guarded(row, now, report)
                if verdict == "key":
                    stop = True
                if verdict in ("retry", "key"):
                    break
        if report.sent or report.retried or report.dropped:  # a round a second: silence is normal
            logger.info(
                "crm_round sent=%d retried=%d dropped=%d",
                report.sent,
                report.retried,
                report.dropped,
            )
        return report

    # --- one row ---------------------------------------------------------------------------

    async def _guarded(self, row: CrmOutbox, now: datetime, report: CrmRound) -> Verdict:
        """``_handle`` that never raises: a surprise holds back that person's row only."""
        try:
            return await self._handle(row, now, report)
        except Exception as error:
            logger.error(
                "crm_row_failed error_type=%s action=%s row=%d",
                type(error).__name__,
                row.action,
                row.id,
            )
            try:
                return await self._finish(row, _Outcome("retry", "unexpected"), now, report)
            except Exception:  # the database itself failed: leave the row for the next round
                return "retry"

    async def _handle(self, row: CrmOutbox, now: datetime, report: CrmRound) -> Verdict:
        external = str(row.user_id)
        if row.action == "erase":  # the erasure needs no body: a lost key must not stop it
            result = _outcome(*await self._call("DELETE", f"{PREFIX}/candidates/{external}"))
            if result.verdict == "stale":  # already gone: done
                result = _Outcome("sent")
            elif result.verdict == "drop":  # the erasure is never dropped: try again (K4 BV-05)
                result = _Outcome("retry", result.code)
            return await self._finish(row, result, now, report)

        try:
            body: dict[str, Any] = json.loads(self._fernet.decrypt(row.sealed))
        except (InvalidToken, ValueError):
            await self._drop(row, "unreadable", report)
            return "drop"
        known, ref, allow, exists = await self._user_state(row.user_id)
        if row.action == "consent" and body.get("allow") is False and exists:
            # Taking a permission back needs no consent and no current policy (E7, K4 BV-01).
            return await self._withdraw(row, body, external, ref, now, report)
        if not known:
            await self._drop(row, "no_consent", report)
            return "drop"
        result = await self._deliver(row, body, external, ref, allow)
        if result.verdict == "stale":  # a second 404 after registering again: a failure
            result = _Outcome("retry", "http_404")
        return await self._finish(row, result, now, report)

    async def _withdraw(
        self,
        row: CrmOutbox,
        body: dict[str, Any],
        external: str,
        ref: str | None,
        now: datetime,
        report: CrmRound,
    ) -> Verdict:
        if ref is None:  # the CRM never saw this person: nothing to take back
            await self._drop(row, "no_candidate", report)
            return "drop"
        result = _outcome(*await self._send("consent", body, external, ref))
        if result.verdict == "stale":  # the CRM does not know the person: nothing to take back
            await self._set_ref(row.user_id, None)
            result = _Outcome("sent")
        return await self._finish(row, result, now, report)

    async def _deliver(
        self, row: CrmOutbox, body: dict[str, Any], external: str, ref: str | None, allow: bool
    ) -> _Outcome:
        for fresh in (False, True):
            if ref is None:
                registered = await self._register(row.user_id, external, allow)
                if registered.verdict != "sent":
                    return registered
                ref = str(registered.body)
            else:
                await self._rename(row.user_id, external, allow)
            result = _outcome(*await self._send(row.action, body, external, ref))
            if result.verdict != "stale" or fresh:
                return result
            await self._set_ref(row.user_id, None)  # the CRM does not know it: register again
            ref = None
        return _Outcome("retry", "http_404")  # not reached

    async def _send(
        self, action: str, body: dict[str, Any], external: str, ref: str
    ) -> tuple[int | None, Any]:
        if action == "consent":
            return await self._call("PUT", f"{PREFIX}/candidates/{external}/consent", body)
        path = f"{PREFIX}/{'activity' if action == 'activity' else 'career'}"
        return await self._call("POST", path, {**body, "candidate_id": ref})

    async def _register(self, user_id: uuid.UUID, external: str, allow: bool) -> _Outcome:
        full_name = await self._full_name(user_id)
        name = crm_name(user_id, full_name)
        status, answer = await self._call(
            "POST", f"{PREFIX}/candidate", {"external_id": external, "name": name, "allow": allow}
        )
        result = _outcome(status, answer)
        if result.verdict == "stale":
            return _Outcome("retry", "http_404")
        if result.verdict != "sent":
            return result
        ref = answer.get("candidate_id") if isinstance(answer, dict) else None
        if not isinstance(ref, str) or not ref:
            return _Outcome("retry", "bad_reply")
        if not await self._set_ref(user_id, ref):
            # The account went away meanwhile: no orphan candidate stays in the CRM.
            await self._call("DELETE", f"{PREFIX}/candidates/{external}")
            return _Outcome("drop", "no_consent")
        if full_name is not None:
            self._named[user_id] = full_name
        return _Outcome("sent", body=ref)

    async def _rename(self, user_id: uuid.UUID, external: str, allow: bool) -> None:
        """A known person whose CV was saved later: the CRM replaces the code with the name.

        Sent once per name; a failure never holds back the event, the next one tries again.
        """
        full_name = await self._full_name(user_id)
        if full_name is None or self._named.get(user_id) == full_name:
            return
        body = {"external_id": external, "name": crm_name(user_id, full_name), "allow": allow}
        if _outcome(*await self._call("POST", f"{PREFIX}/candidate", body)).verdict == "sent":
            self._named[user_id] = full_name

    async def _full_name(self, user_id: uuid.UUID) -> str | None:
        """The name on the saved CV; ``None`` without a CV or when it cannot be read."""
        async with self._database.session() as session:
            item = await VaultRepository(session).find(user_id, "profile")
            sealed = None if item is None else item.sealed
        if sealed is None:
            return None
        try:
            cv = CV.model_validate_json(self._fernet.decrypt(sealed))
        except (InvalidToken, ValueError):
            return None
        return " ".join((cv.contact.full_name or "").split()) or None

    async def _finish(
        self, row: CrmOutbox, result: _Outcome, now: datetime, report: CrmRound
    ) -> Verdict:
        if result.verdict == "sent":
            await self._remove(row.id)
            report.sent += 1
            return "sent"
        if result.verdict == "drop":
            await self._drop(row, result.code, report)
            return "drop"
        attempts = row.attempts + 1
        if result.verdict == "key":
            logger.error("crm_key_rejected status=%s", result.code.removeprefix("http_"))
        elif row.action != "erase" and attempts >= self._settings.crm_max_attempts:
            await self._drop(row, "attempts", report)
            return "drop"
        exponent = min(attempts - 1, _MAX_EXPONENT)
        delay = min(
            self._settings.crm_retry_base_seconds * (2**exponent),
            self._settings.crm_retry_max_seconds,
        )
        async with self._database.session() as session:
            await CrmOutboxRepository(session).retry_later(
                row.id,
                attempts=attempts,
                next_attempt_at=now + timedelta(seconds=delay),
                last_error=result.code,
            )
        report.retried += 1
        return "key" if result.verdict == "key" else "retry"

    # --- small steps -----------------------------------------------------------------------

    async def _call(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> tuple[int | None, Any]:
        try:
            reply = await self._transport.request(method, path, body)
        except OSError:  # includes CrmUnreachableError and timeouts
            return None, None
        return int(reply.status), reply.body

    async def _user_state(self, user_id: uuid.UUID) -> tuple[bool, str | None, bool, bool]:
        """(consent for the policy in force, CRM ref, marketing choice, the account exists)."""
        async with self._database.session() as session:
            user = await UserRepository(session).get(user_id)
            if user is None:
                return False, None, False, False
            if user.consent_policy_version != self._settings.privacy_policy_version:
                # consent is for the policy in force, checked just before sending (spec 4.1)
                return False, user.crm_ref, False, True
            return True, user.crm_ref, bool(user.marketing_opt_in), True

    async def _set_ref(self, user_id: uuid.UUID, ref: str | None) -> bool:
        async with self._database.session() as session:
            return await UserRepository(session).set_crm_ref(user_id, ref)

    async def _remove(self, row_id: int) -> None:
        async with self._database.session() as session:
            await CrmOutboxRepository(session).delete(row_id)

    async def _drop(self, row: CrmOutbox, reason: str, report: CrmRound) -> None:
        await self._remove(row.id)
        report.dropped += 1
        logger.warning("crm_event_dropped reason=%s action=%s row=%d", reason, row.action, row.id)


async def crm_loop(sender: CrmSender, poll: float) -> None:
    """Sleep, send a round, repeat. Ends only when cancelled; a failed round is only logged."""
    while True:
        await asyncio.sleep(poll)
        try:
            await sender.run_once()
        except Exception as error:
            logger.error("crm_round_failed error_type=%s", type(error).__name__)
