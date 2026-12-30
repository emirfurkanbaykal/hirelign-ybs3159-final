"""The vault routes: keep a CV in the account, and one job alert that searches by itself.

Orchestrators, like the other routes: the rules are in ``app.services.vault`` and
``app.services.alerts``. Everything here is the person's own and is answered with ``no-store``.
Removing things is in ``users.py`` (it is never behind the consent gate). Saving a CV is a choice
made on purpose: the CV is sent here only when the person presses "save".
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Response

from app.api.dependencies import (
    AnalysisCacheDep,
    ConsentedUserDep,
    PostingCacheDep,
    get_app_settings,
    get_embedding_provider,
    get_http_client,
    get_llm_provider,
    get_mailer,
    get_usage_service,
    get_vault_service,
)
from app.api.guards import masked_ai_failures, time_limit
from app.api.quota import require_quota
from app.core.config import Settings
from app.core.embeddings import EmbeddingProvider
from app.core.llm import ILLMProvider
from app.core.vault import AlertHoursError, AlertNeedsEmailError, MailNotConfiguredError
from app.schemas.cv import CV
from app.schemas.error import ErrorResponse
from app.schemas.vault import (
    AlertSettings,
    AlertView,
    SavedCvStatus,
    SavedJob,
    SavedJobsView,
    SavedJobWrite,
)
from app.services.alerts import manual_runs_per_day, run_alert, runs_per_day
from app.services.jobs import HttpClient, build_job_search
from app.services.llm.metered import MeteredLLMProvider
from app.services.mail import Mailer
from app.services.match.decisions import decisions_basis
from app.services.usage import UsageService
from app.services.vault import VaultService

router = APIRouter(prefix="/api/v1/vault", tags=["vault"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    404: {"model": ErrorResponse, "description": "There is nothing saved"},
    503: {"model": ErrorResponse, "description": "The vault is not set up on this server"},
}
_NO_STORE = {"Cache-Control": "no-store"}


@router.put("/cv", response_model=SavedCvStatus, summary="Keep my CV in my account")
async def save_cv(
    body: CV,
    response: Response,
    user: ConsentedUserDep,
    vault: Annotated[VaultService, Depends(get_vault_service)],
) -> SavedCvStatus:
    """Replace the saved CV with this one (sealed). The person asked for this, on purpose."""
    response.headers.update(_NO_STORE)
    return await vault.save_cv(user.id, body)


@router.get("/cv", response_model=CV, summary="My saved CV", responses=_ERRORS)
async def read_cv(
    response: Response,
    user: ConsentedUserDep,
    vault: Annotated[VaultService, Depends(get_vault_service)],
) -> CV:
    response.headers.update(_NO_STORE)
    return await vault.load_cv(user.id)


@router.get("/cv/status", response_model=SavedCvStatus, summary="Do I have a saved CV?")
async def cv_status(
    response: Response,
    user: ConsentedUserDep,
    vault: Annotated[VaultService, Depends(get_vault_service)],
) -> SavedCvStatus:
    response.headers.update(_NO_STORE)
    return await vault.cv_status(user.id)


@router.get(
    "/jobs", response_model=SavedJobsView, summary="The postings I liked, applied to or hid"
)
async def saved_jobs(
    response: Response,
    user: ConsentedUserDep,
    vault: Annotated[VaultService, Depends(get_vault_service)],
) -> SavedJobsView:
    """The lists of the jobs page, newest first (sealed in the account)."""
    response.headers.update(_NO_STORE)
    return SavedJobsView.of(await vault.saved_jobs(user.id))


@router.put(
    "/jobs", response_model=SavedJobsView, summary="Like, mark as applied, or hide a posting"
)
async def mark_job(
    body: SavedJobWrite,
    response: Response,
    user: ConsentedUserDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    analyses: AnalysisCacheDep,
    vault: Annotated[VaultService, Depends(get_vault_service)],
) -> SavedJobsView:
    """One entry per posting address: a new mark replaces the old one. The card is kept
    (title, company, place, score, link) with the requirements read from the posting, never the
    posting's text."""
    response.headers.update(_NO_STORE)
    decisions = None
    if analyses is not None and body.posting is not None:
        decisions = analyses.decisions(str(user.id), decisions_basis(body.posting, settings))
    return SavedJobsView.of(await vault.mark_job(user.id, body, decisions))


@router.get(
    "/jobs/{job_id}",
    response_model=SavedJob,
    response_model_exclude={"decisions"},
    summary="One saved posting",
    responses=_ERRORS,
)
async def saved_job(
    job_id: Annotated[str, Path(pattern=r"^[0-9a-f]{16}$")],
    response: Response,
    user: ConsentedUserDep,
    vault: Annotated[VaultService, Depends(get_vault_service)],
) -> SavedJob:
    """The entry with its requirements (404 ``saved_job_not_found``, also for someone else's)."""
    response.headers.update(_NO_STORE)
    return await vault.load_job(user.id, job_id)


@router.delete(
    "/jobs/{job_id}", response_model=SavedJobsView, summary="Take a saved posting off by id"
)
async def remove_job(
    job_id: Annotated[str, Path(pattern=r"^[0-9a-f]{16}$")],
    response: Response,
    user: ConsentedUserDep,
    vault: Annotated[VaultService, Depends(get_vault_service)],
) -> SavedJobsView:
    """By id (never by link, so no address is in a path). An unknown id changes nothing."""
    response.headers.update(_NO_STORE)
    return SavedJobsView.of(await vault.remove_job(user.id, job_id))


@router.put("/alert", response_model=AlertView, summary="Set my job alert")
async def set_alert(
    body: AlertSettings,
    response: Response,
    user: ConsentedUserDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    vault: Annotated[VaultService, Depends(get_vault_service)],
    mailer: Annotated[Mailer | None, Depends(get_mailer)],
) -> AlertView:
    """One alert per account: this creates it, or changes its settings (its findings stay).

    A switched-on alert tells what it finds by e-mail (the scheduled search runs while the person
    is away), so it needs the person's address and their tick, and a server that can send mail.
    """
    allowed = runs_per_day(settings, user.plan)
    if len(body.hours) > allowed:
        raise AlertHoursError(f"The plan allows {allowed} search hours.")
    if body.enabled:
        if mailer is None:
            raise MailNotConfiguredError("This installation cannot send e-mail.")
        if not body.wants_email or await vault.load_contact(user.id) is None:
            raise AlertNeedsEmailError("The alert needs an account e-mail address and consent.")
    response.headers.update(_NO_STORE)
    return _with_limits(await vault.save_alert(user.id, body), vault, settings, user.plan)


@router.get("/alert", response_model=AlertView, summary="My job alert", responses=_ERRORS)
async def read_alert(
    response: Response,
    user: ConsentedUserDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    vault: Annotated[VaultService, Depends(get_vault_service)],
) -> AlertView:
    response.headers.update(_NO_STORE)
    return _with_limits(await vault.get_alert(user.id), vault, settings, user.plan)


@router.post("/alert/seen", response_model=AlertView, summary="Mark what I found as seen")
async def mark_seen(
    response: Response,
    user: ConsentedUserDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    vault: Annotated[VaultService, Depends(get_vault_service)],
) -> AlertView:
    response.headers.update(_NO_STORE)
    return _with_limits(await vault.mark_seen(user.id), vault, settings, user.plan)


@router.post(
    "/alert/run",
    response_model=AlertView,
    summary="Search my alert now",
    responses=_ERRORS,
    dependencies=[Depends(require_quota)],
)
async def run_my_alert(
    response: Response,
    user: ConsentedUserDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    vault: Annotated[VaultService, Depends(get_vault_service)],
    llm: Annotated[ILLMProvider, Depends(get_llm_provider)],
    embeddings: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    usage: Annotated[UsageService, Depends(get_usage_service)],
    http: Annotated[HttpClient, Depends(get_http_client)],
    postings: PostingCacheDep,
) -> AlertView:
    """Search once now with the saved CV. This is extra: it does not use the chosen hours.

    The plan decides how many times in 24 hours (free 3, paid 5; 429 ``alert_limit_reached`` when
    they are used), and it costs from the month's quota (429 ``quota_exceeded``). One at a time for
    each person, so presses sent together are counted. The person is present, so no e-mail is sent.
    """
    limit = manual_runs_per_day(settings, user.plan)
    vault.check_may_run(await vault.get_alert(user.id), limit)
    with masked_ai_failures():
        async with usage.track("match_analyze", user.id) as meter:
            search = build_job_search(
                settings,
                MeteredLLMProvider(llm, meter),
                embeddings,
                http,
                posting_cache=postings,
                meter=meter,
            )
            with time_limit(settings.match_timeout_seconds):
                result = await run_alert(
                    vault, search, user.id, keep=settings.alerts_keep_matches, manual=True
                )
    response.headers.update(_NO_STORE)
    return _with_limits(result, vault, settings, user.plan)


def _with_limits(view: AlertView, vault: VaultService, settings: Settings, plan: str) -> AlertView:
    """The alert with the limits of the plan beside it."""
    return view.model_copy(
        update={
            "hours_limit": runs_per_day(settings, plan),
            "manual_left": vault.manual_runs_left(view, manual_runs_per_day(settings, plan)),
        }
    )
