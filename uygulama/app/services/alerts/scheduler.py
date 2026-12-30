"""The round of the alerts: every hour, every alert that is due is searched once.

Cheap on purpose (it is paid for with a model):

* the person chooses the hours of the day (Turkish time) when the alert is searched; the plan
  sets how many (free: 3, paid: 5, see ``plans.py``). An alert is due at its next chosen hour;
* one round runs **at most** ``ALERTS_MAX_RUNS_PER_HOUR`` alerts;
* listings an alert already has are not scored again (see ``run_alert``);
* an alert is *claimed* with one UPDATE before it runs, so two processes cannot search it twice.

One failing alert never stops the others; the log holds the error type only, never a CV or a
keyword. Each run is counted in the account's usage like a manual search (``match_analyze``).
Turn the scheduler on in **one** process only (``ALERTS_SCHEDULER_ENABLED``).
"""

import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.core.config import Settings
from app.core.database import Database
from app.core.embeddings import EmbeddingProvider
from app.core.llm import ILLMProvider
from app.db.repositories import UsageLogRepository, UserRepository, VaultRepository
from app.schemas.vault import AlertState
from app.services.alerts.plans import runs_per_day
from app.services.alerts.runner import run_alert
from app.services.alerts.unsubscribe import link, make_token
from app.services.jobs import HttpClient, build_job_search
from app.services.llm.metered import MeteredLLMProvider
from app.services.mail import Mailer
from app.services.usage import UsageService
from app.services.vault import Sealer, VaultService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AlertRuntime:
    """What a night needs: the database, the settings and the clients (made once by the app)."""

    database: Database
    settings: Settings
    llm: ILLMProvider
    embeddings: EmbeddingProvider
    http: HttpClient
    mailer: Mailer | None = None


def seconds_until_next_round(now: datetime) -> float:
    """Seconds from ``now`` to the next full hour."""
    moment = now.astimezone(timezone.utc)
    following = (moment + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    return (following - moment).total_seconds()


def vault_for(items: VaultRepository, settings: Settings) -> VaultService:
    """The vault service on this session, sealed with the key of the settings (if there is one)."""
    key = settings.vault_key.get_secret_value() if settings.vault_key else None
    return VaultService(items, Sealer(key) if key else None)


async def run_due(runtime: AlertRuntime) -> int:
    """Search every alert that is due (up to the night's ceiling). Returns how many ran."""
    settings = runtime.settings
    async with runtime.database.session() as session:
        due = await vault_for(VaultRepository(session), settings).due_user_ids(
            settings.alerts_max_runs_per_hour
        )
    ran = 0
    for user_id in due:
        if await _run_one(runtime, user_id):
            ran += 1
    logger.info("alerts_round due=%d ran=%d", len(due), ran)
    return ran


async def _run_one(runtime: AlertRuntime, user_id: uuid.UUID) -> bool:
    settings = runtime.settings
    try:
        async with runtime.database.session() as session:
            vault = vault_for(VaultRepository(session), settings)
            owner = await UserRepository(session).get(user_id)
            if owner is None:
                return False
            chosen = (await vault.get_alert(user_id)).settings.search_hours
            hours = chosen[: runs_per_day(settings, owner.plan)]  # a lower plan keeps fewer hours
            if not await vault.claim(user_id, hours):
                return False  # another process took it
            usage = UsageService(UsageLogRepository(session), UserRepository(session))
            async with usage.track("match_analyze", user_id) as meter:
                search = build_job_search(
                    settings,
                    MeteredLLMProvider(runtime.llm, meter),
                    runtime.embeddings,
                    runtime.http,
                    meter=meter,
                )
                await asyncio.wait_for(
                    run_alert(
                        vault,
                        search,
                        user_id,
                        keep=settings.alerts_keep_matches,
                        mailer=runtime.mailer,
                        unsubscribe_url=_unsubscribe_url(settings, user_id),
                        to=await vault.load_contact(user_id),
                    ),
                    timeout=settings.match_timeout_seconds * 2,
                )
        return True
    except Exception as error:
        logger.warning("alert_run_failed type=%s", type(error).__name__)
        await _record_failure(runtime, user_id)
        return False


def _unsubscribe_url(settings: Settings, user_id: uuid.UUID) -> str | None:
    if not settings.public_base_url:
        return None
    token = make_token(settings.jwt_secret.get_secret_value(), user_id)
    return link(settings.public_base_url, token)


async def _record_failure(runtime: AlertRuntime, user_id: uuid.UUID) -> None:
    """Remember that the run failed (the person sees it; the next try is at the next hour)."""
    try:
        async with runtime.database.session() as session:
            vault = vault_for(VaultRepository(session), runtime.settings)
            current = await vault.get_alert(user_id)
            state = AlertState(**current.model_dump(include=set(AlertState.model_fields)))
            failed = state.model_copy(
                update={"last_run_at": datetime.now(timezone.utc), "last_status": "error"}
            )
            await vault.store_run(user_id, failed)
    except Exception as error:  # the alert may be gone: nothing more to do
        logger.info("alert_failure_not_recorded type=%s", type(error).__name__)


async def alert_loop(runtime: AlertRuntime) -> None:
    """Sleep until the next full hour, run what is due, repeat. Ends only when cancelled."""
    while True:
        await asyncio.sleep(seconds_until_next_round(datetime.now(timezone.utc)))
        try:
            await run_due(runtime)
        except Exception as error:
            logger.error("alerts_round_failed type=%s", type(error).__name__)
