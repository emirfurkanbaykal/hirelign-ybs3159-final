"""The vault: keep a CV and one job alert in an account, sealed, until the person removes them.

The service decides *what* is kept and *how it is sealed*; the repository stores the bytes. Nothing
here is logged except counts and codes: never a CV, a keyword or a listing.

Rules (the tests check them):

* Nothing is kept unless the person asks (a route is called on purpose); nothing is kept without a
  vault key (``VaultNotConfiguredError``).
* One CV and one alert per account: saving again replaces.
* Removing is a hard delete. Erasing the account removes everything (see ``UserRepository``).
"""

import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.vault import (
    AlertLimitReachedError,
    AlertNotFoundError,
    SavedCvNotFoundError,
    SavedJobNotFoundError,
    VaultNotConfiguredError,
    VaultUnreadableError,
)
from app.db.repositories import VaultRepository
from app.schemas.accounts import VaultItemWrite
from app.schemas.cv import CV
from app.schemas.decision import ColorCode
from app.schemas.decisions import SavedDecisions
from app.schemas.vault import (
    MAX_SAVED_JOBS,
    AlertSettings,
    AlertState,
    AlertView,
    SavedAnalysis,
    SavedCvStatus,
    SavedJob,
    SavedJobs,
    SavedJobWrite,
)
from app.services.jobs.hits import canonical_url
from app.services.match.mine import band_of
from app.services.vault.schedule import next_slot
from app.services.vault.sealer import Sealer

logger = logging.getLogger(__name__)


_COLOR: dict[str, ColorCode] = {"red": "RED", "yellow": "YELLOW", "green": "GREEN"}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc(moment: datetime) -> datetime:
    """A stored moment as UTC (a database may hand it back without its zone)."""
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


class VaultService:
    def __init__(
        self,
        items: VaultRepository,
        sealer: Sealer | None,
        *,
        clock: Callable[[], datetime] = utc_now,
        require_consent: bool = False,
    ) -> None:
        self._items = items
        self._require_consent = require_consent
        self._sealer = sealer
        self._clock = clock

    async def _put(self, data: VaultItemWrite) -> Any:
        """Write, re-checking the explicit consent in the same transaction (a request's service)."""
        return await self._items.put(data, require_consent=self._require_consent)

    def _sealed(self) -> Sealer:
        if self._sealer is None:
            raise VaultNotConfiguredError("This installation has no vault key.")
        return self._sealer

    # --- the CV ----------------------------------------------------------------------------

    async def save_cv(self, user_id: uuid.UUID, cv: CV) -> SavedCvStatus:
        """Keep the whole CV; an evidence bank kept by an earlier version goes with this write."""
        sealer = self._sealed()
        item = await self._put(
            VaultItemWrite(
                user_id=user_id, kind="profile", sealed=sealer.seal(cv.model_dump_json().encode())
            )
        )
        await self._items.remove(user_id, "evidence")
        await self._items.commit()
        logger.info("vault_cv_saved")
        return SavedCvStatus(saved=True, updated_at=item.updated_at)

    async def load_cv(self, user_id: uuid.UUID) -> CV:
        sealer = self._sealed()
        item = await self._items.find(user_id, "profile")
        if item is None:
            raise SavedCvNotFoundError("There is no saved CV.")
        return CV.model_validate_json(sealer.unseal(item.sealed))

    async def cv_status(self, user_id: uuid.UUID) -> SavedCvStatus:
        item = await self._items.find(user_id, "profile")
        return SavedCvStatus(saved=item is not None, updated_at=item.updated_at if item else None)

    async def delete_cv(self, user_id: uuid.UUID) -> bool:
        """Remove the CV, and what the model decided about it in the saved postings."""
        removed = await self._items.remove(user_id, "profile")
        await self._forget_decisions(user_id)
        await self._items.commit()
        logger.info("vault_cv_deleted removed=%d", int(removed))
        return removed

    async def _forget_decisions(self, user_id: uuid.UUID) -> None:
        """Take the decisions (names of CV skills) out of the saved postings (not committed).

        Not behind the consent: it only removes. A list this server cannot open is left as it is,
        so the CV can still be deleted.
        """
        try:
            current = await self.saved_jobs(user_id)
        except (VaultNotConfiguredError, VaultUnreadableError):
            return
        if all(job.decisions is None for job in current.jobs):
            return
        saved = SavedJobs(jobs=[job.model_copy(update={"decisions": None}) for job in current.jobs])
        sealed = self._sealed().seal(saved.model_dump_json().encode())
        await self._items.put(VaultItemWrite(user_id=user_id, kind="jobs", sealed=sealed))

    # --- the contact: the address of an account that signs in with e-mail or Google ---------------

    async def save_contact(self, user_id: uuid.UUID, email: str) -> None:
        sealer = self._sealed()
        await self._put(
            VaultItemWrite(user_id=user_id, kind="contact", sealed=sealer.seal(email.encode()))
        )
        await self._items.commit()

    async def load_contact(self, user_id: uuid.UUID) -> str | None:
        """The address of the account, or ``None`` (an account that signs in with a user name)."""
        sealer = self._sealed()
        item = await self._items.find(user_id, "contact")
        return sealer.unseal(item.sealed).decode() if item else None

    # --- the jobs page: liked, applied, hidden (review issue #6) --------------------------------

    async def saved_jobs(self, user_id: uuid.UUID) -> SavedJobs:
        """What the person marked on the jobs page (empty when nothing)."""
        sealer = self._sealed()
        item = await self._items.find(user_id, "jobs")
        if item is None:
            return SavedJobs()
        return SavedJobs.model_validate_json(sealer.unseal(item.sealed))

    async def mark_job(
        self, user_id: uuid.UUID, job: SavedJobWrite, decisions: SavedDecisions | None = None
    ) -> SavedJobs:
        """Mark a listing (one entry per address: a new mark replaces the old one).

        ``applied_at`` is kept once set, so "applied" stays dated even if the card is liked again.
        ``decisions`` is what the model decided in the analysis of ``job.posting`` (from the
        server's own memory, never from the client).
        Past ``MAX_SAVED_JOBS`` the oldest hidden entries go first, then the oldest others.
        """
        sealer = self._sealed()
        current = await self.saved_jobs(user_id)
        url = canonical_url(job.url)
        now = self._clock()
        old = next((entry for entry in current.jobs if canonical_url(entry.url) == url), None)
        status = job.status or (old.status if old else "liked")
        applied_at = old.applied_at if old else None
        if status == "applied" and applied_at is None:
            applied_at = now
        analysis = (
            SavedAnalysis(**job.analysis.model_dump(), analyzed_at=now)
            if job.analysis
            else (old.analysis if old else None)
        )
        score, color = job.score, job.color_code
        if score is None and old is not None:
            # A label change from the jobs page sends no score: the one already kept stays.
            score, color = old.score, color or old.color_code
        if analysis is not None:
            score = analysis.score
            color = _COLOR[band_of(score)]
        posting = old.posting if old else None  # a label change never loses the requirements
        decided = old.decisions if old else None
        if job.posting is not None:  # "not counted" names are no requirement: they are not kept
            posting = job.posting.model_copy(update={"not_counted": []})
            same = old is not None and old.posting == posting
            decided = decisions or (decided if same else None)
        entry = SavedJob(
            url=url,
            title=job.title,
            company=job.company,
            place=job.place,
            score=score,
            color_code=color,
            status=status,
            analysis=analysis,
            posting=posting,
            decisions=decided,
            saved_at=now,
            applied_at=applied_at,
        )
        jobs = [entry, *(item for item in current.jobs if canonical_url(item.url) != url)]
        while len(jobs) > MAX_SAVED_JOBS:
            # The entry just marked (index 0) is never the one that goes.
            hidden = [index for index, item in enumerate(jobs) if index and item.status == "hidden"]
            jobs.pop(hidden[-1] if hidden else len(jobs) - 1)
        saved = SavedJobs(jobs=jobs)
        await self._put(
            VaultItemWrite(
                user_id=user_id, kind="jobs", sealed=sealer.seal(saved.model_dump_json().encode())
            )
        )
        await self._items.commit()
        logger.info(
            "vault_job_marked status=%s count=%d analysis=%s",
            status,
            len(jobs),
            str(analysis is not None).lower(),
        )
        return saved

    async def load_job(self, user_id: uuid.UUID, job_id: str) -> SavedJob:
        """The kept entry with this id, with its requirements.

        Raises:
            SavedJobNotFoundError: This account has no such entry.
        """
        for job in (await self.saved_jobs(user_id)).jobs:
            if job.id == job_id:
                return job
        raise SavedJobNotFoundError("There is no saved posting with this id.")

    async def remove_job(self, user_id: uuid.UUID, job_id: str) -> SavedJobs:
        """Take the entry with this id off the list (no error if it was not there)."""
        sealer = self._sealed()
        current = await self.saved_jobs(user_id)
        jobs = [item for item in current.jobs if item.id != job_id]
        if len(jobs) == len(current.jobs):
            return current
        saved = SavedJobs(jobs=jobs)
        await self._put(
            VaultItemWrite(
                user_id=user_id, kind="jobs", sealed=sealer.seal(saved.model_dump_json().encode())
            )
        )
        await self._items.commit()
        return saved

    async def delete_jobs(self, user_id: uuid.UUID) -> bool:
        removed = await self._items.remove(user_id, "jobs")
        await self._items.commit()
        logger.info("vault_jobs_deleted removed=%d", int(removed))
        return removed

    # --- the alert -------------------------------------------------------------------------

    async def get_alert(self, user_id: uuid.UUID) -> AlertView:
        sealer = self._sealed()
        item = await self._items.find(user_id, "alert")
        if item is None:
            raise AlertNotFoundError("There is no job alert.")
        state = AlertState.model_validate_json(sealer.unseal(item.sealed))
        return self._view(state, item.due_at)

    async def save_alert(self, user_id: uuid.UUID, settings: AlertSettings) -> AlertView:
        """Create the alert, or change its settings (what it found so far is kept).

        The next search is at the next chosen hour, never sooner: saving again and again does not
        buy searches (and "search now" is limited by itself).
        """
        try:
            old = await self.get_alert(user_id)
            state = AlertState(**old.model_dump(include=set(AlertState.model_fields))).model_copy(
                update={"settings": settings}
            )
        except AlertNotFoundError:
            state = AlertState(settings=settings)
        return await self._store(user_id, state, due=self._next_due(state))

    async def store_run(self, user_id: uuid.UUID, state: AlertState) -> AlertView:
        """Keep what a run found; the next one is at the next chosen hour (when the alert is on)."""
        return await self._store(user_id, state, due=self._next_due(state))

    async def mark_seen(self, user_id: uuid.UUID) -> AlertView:
        old = await self.get_alert(user_id)
        state = AlertState(**old.model_dump(include=set(AlertState.model_fields)))
        seen = [match.model_copy(update={"new": False}) for match in state.matches]
        item = await self._items.find(user_id, "alert")
        return await self._store(
            user_id,
            state.model_copy(update={"matches": seen}),
            due=item.due_at if item else None,
        )

    async def delete_alert(self, user_id: uuid.UUID) -> bool:
        removed = await self._items.remove(user_id, "alert")
        await self._items.commit()
        logger.info("vault_alert_deleted removed=%d", int(removed))
        return removed

    async def due_user_ids(self, limit: int) -> list[uuid.UUID]:
        return [item.user_id for item in await self._items.due(self._clock(), limit)]

    async def claim(self, user_id: uuid.UUID, hours: list[int]) -> bool:
        """Take a due alert for this run (a second process cannot take it as well).

        The alert's moment moves to the next chosen hour in the same statement.
        """
        now = self._clock()
        taken = await self._items.claim(user_id, now, next_slot(hours, now))
        await self._items.commit()
        return taken

    def check_may_run(self, view: AlertView, limit: int) -> None:
        """Refuse a "search now" beyond ``limit`` presses in the last 24 hours.

        Raises:
            AlertLimitReachedError: The plan's extra searches of the day are used.
        """
        if self.manual_runs_left(view, limit) <= 0:
            raise AlertLimitReachedError("The plan allows no further search of the alert now.")

    def manual_runs_left(self, view: AlertView, limit: int) -> int:
        since = self._clock() - timedelta(hours=24)
        used = sum(1 for moment in view.manual_runs if _utc(moment) > since)
        return max(0, limit - used)

    def with_manual_run(self, state: AlertState) -> AlertState:
        """The state with this press of "search now" counted (older ones, past 24 hours, go)."""
        now = self._clock()
        since = now - timedelta(hours=24)
        kept = [moment for moment in state.manual_runs if _utc(moment) > since]
        return state.model_copy(update={"manual_runs": [*kept, now]})

    async def unsubscribe(self, user_id: uuid.UUID) -> bool:
        """Switch the e-mails of the alert off. ``True`` if there was an alert to change."""
        try:
            old = await self.get_alert(user_id)
        except AlertNotFoundError:
            return False
        state = AlertState(**old.model_dump(include=set(AlertState.model_fields)))
        quiet = state.settings.model_copy(update={"email_consent": False, "enabled": False})
        # An alert that cannot tell anyone is switched off, and no search is due.
        await self._store(user_id, state.model_copy(update={"settings": quiet}), due=None)
        return True

    def _next_due(self, state: AlertState) -> datetime | None:
        if not state.settings.enabled:
            return None
        return next_slot(state.settings.search_hours, self._clock())

    # --- inside ----------------------------------------------------------------------------

    async def _store(
        self, user_id: uuid.UUID, state: AlertState, *, due: datetime | None
    ) -> AlertView:
        sealer = self._sealed()
        item = await self._put(
            VaultItemWrite(
                user_id=user_id,
                kind="alert",
                sealed=sealer.seal(state.model_dump_json().encode()),
                due_at=due,
            )
        )
        await self._items.commit()
        return self._view(state, item.due_at)

    @staticmethod
    def _view(state: AlertState, due_at: datetime | None) -> AlertView:
        return AlertView(
            **state.model_dump(),
            next_run_at=due_at,
            new_count=sum(1 for match in state.matches if match.new),
        )
