"""Run one job alert: search with the saved CV, keep what is new and fits, remember the run.

Only the job titles and skills of the CV leave the server, as in the job search (a CV is never
sent). The search is the same service as the manual one, with one saving: listings the alert already
has are skipped before the links are checked and before anything is scored.

The alert tells its findings by e-mail (scheduled or "search now"), only when the person ticked the
e-mail consent. A mail that fails never fails the run: the status says ``mail_failed``.
"""

import logging
import uuid
from datetime import datetime, timezone

from app.core.vault import AlertNotFoundError, SavedCvNotFoundError
from app.schemas.jobs import JobSearchRequest
from app.schemas.vault import AlertMatch, AlertState, AlertView
from app.services.alerts.matches import known_urls, merge
from app.services.jobs import JobSearchService
from app.services.mail import Mailer, alert_email
from app.services.vault import VaultService

logger = logging.getLogger(__name__)

LISTINGS_PER_RUN = 5


async def run_alert(
    vault: VaultService,
    search: JobSearchService,
    user_id: uuid.UUID,
    *,
    keep: int,
    manual: bool = False,
    mailer: Mailer | None = None,
    unsubscribe_url: str | None = None,
    to: str | None = None,
) -> AlertView:
    """Search once for this account's alert and store the result.

    ``manual`` is a press of "search now": it is counted against the extra searches of the day and
    never mailed. A scheduled search (the chosen hours) is not counted there.

    Raises:
        AlertNotFoundError: The account has no alert.
        JobSearchError / LLMError: The search failed (the caller decides what to tell).
    """
    current = await vault.get_alert(user_id)
    state = AlertState(**current.model_dump(include=set(AlertState.model_fields)))
    now = datetime.now(timezone.utc)
    try:
        cv = await vault.load_cv(user_id)
    except SavedCvNotFoundError:
        logger.info("alert_run status=no_cv")
        return await vault.store_run(
            user_id,
            state.model_copy(update={"last_run_at": now, "last_status": "no_cv"}),
        )
    request = JobSearchRequest(
        cv=cv,
        location=state.settings.location,
        focus=state.settings.focus,
        limit=LISTINGS_PER_RUN,
    )
    result = await search.search_scored(request, skip_urls=known_urls(state))
    updated = merge(state, result.listings, now, keep=keep)
    fresh = [match for match in updated.matches if match.found_at == now]
    logger.info("alert_run status=ok found=%d new=%d", len(result.listings), len(fresh))
    sent, status = 0, "ok"
    if fresh and mailer is not None:  # a search made by the person on screen is shown, not mailed
        if await _tell(mailer, updated, fresh, unsubscribe_url, to):
            sent = len(fresh)
            told = {match.url for match in fresh}
            updated = updated.model_copy(
                update={
                    "matches": [
                        m.model_copy(update={"mailed": True, "new": False}) if m.url in told else m
                        for m in updated.matches
                    ]
                }
            )
        else:
            status = "mail_failed"
    finished = updated.model_copy(update={"last_sent": sent, "last_status": status})
    return await vault.store_run(user_id, vault.with_manual_run(finished) if manual else finished)


async def _tell(
    mailer: Mailer,
    state: AlertState,
    fresh: list[AlertMatch],
    unsubscribe_url: str | None,
    to: str | None,
) -> bool:
    """E-mail the new listings. ``False`` if they could not be sent (the run still counts)."""
    if not (unsubscribe_url and to and state.settings.wants_email):
        return False
    subject, body = alert_email(fresh, unsubscribe_url)
    try:
        await mailer.send(to, subject, body, unsubscribe_url=unsubscribe_url)
    except Exception as error:  # a mail that fails never fails the run; the address is not logged
        logger.warning("alert_mail status=failed type=%s", type(error).__name__)
        return False
    logger.info("alert_mail status=sent count=%d", len(fresh))
    return True


__all__ = ["AlertNotFoundError", "run_alert"]
