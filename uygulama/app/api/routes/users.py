"""Account routes: the signed-in user's own account: take a copy of it, or erase it."""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.api.dependencies import (
    AnalysisCacheDep,
    CurrentUserDep,
    get_account_exporter,
    get_account_service,
    get_vault_service,
)
from app.schemas.career import CareerStatus, CareerWrite, OnboardingStatus
from app.schemas.error import ErrorResponse
from app.schemas.export import AccountProfile, DataExport
from app.services.accounts import AccountExporter, AccountService
from app.services.vault import VaultService

router = APIRouter(prefix="/api/v1/users", tags=["users"])


@router.put(
    "/me/career",
    response_model=CareerStatus,
    summary="Say where I am in the job search",
    responses={401: {"model": ErrorResponse, "description": "Not authenticated"}},
)
async def set_my_career(
    body: CareerWrite,
    user: CurrentUserDep,
    accounts: Annotated[AccountService, Depends(get_account_service)],
    response: Response,
) -> CareerStatus:
    """Keep the person's own statement (or take it back with ``null``). The consent is not needed.

    The value is never logged, and nothing is sent anywhere.
    """
    response.headers["Cache-Control"] = "no-store"
    kept = await accounts.set_career(user.id, body.status, datetime.now(timezone.utc))
    return CareerStatus.model_validate({"status": kept[0], "changed_at": kept[1]})


@router.put(
    "/me/onboarding",
    response_model=OnboardingStatus,
    summary="I finished the introduction",
    responses={401: {"model": ErrorResponse, "description": "Not authenticated"}},
)
async def finish_my_onboarding(
    user: CurrentUserDep,
    accounts: Annotated[AccountService, Depends(get_account_service)],
    response: Response,
) -> OnboardingStatus:
    """No body. The first date is kept: calling it again changes nothing."""
    response.headers["Cache-Control"] = "no-store"
    done = await accounts.finish_onboarding(user.id, datetime.now(timezone.utc))
    return OnboardingStatus(done_at=done)


@router.get(
    "/me",
    response_model=AccountProfile,
    summary="My account (for the profile page)",
    responses={401: {"model": ErrorResponse, "description": "Not authenticated"}},
)
async def my_profile(
    user: CurrentUserDep,
    exporter: Annotated[AccountExporter, Depends(get_account_exporter)],
    response: Response,
) -> AccountProfile:
    """The account of the token: address, plan, consent, how it signs in. Never cached.

    Not behind the consent gate: the profile is where a person also leaves (copy, erase).
    """
    response.headers["Cache-Control"] = "no-store"
    return await exporter.profile(user.id)


@router.get(
    "/me/export",
    response_model=DataExport,
    summary="Download a copy of my data",
    responses={401: {"model": ErrorResponse, "description": "Not authenticated"}},
)
async def export_my_data(
    user: CurrentUserDep,
    exporter: Annotated[AccountExporter, Depends(get_account_exporter)],
    response: Response,
) -> DataExport:
    """Everything this server keeps about the account of the token, as JSON (right of access).

    Never behind the consent gate: a person may always see what is kept about them. Offered as a
    file (``Content-Disposition``) and never cached.
    """
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Disposition"] = 'attachment; filename="hirelign-my-data.json"'
    return await exporter.export(user.id)


async def _forget_analyses(user: CurrentUserDep, analyses: AnalysisCacheDep) -> None:
    """The remembered analyses hold lines of the saved CV: they go with it."""
    if analyses is not None:
        analyses.forget_user(str(user.id))


@router.delete(
    "/me",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(_forget_analyses)],
    summary="Delete my account",
    responses={
        204: {"description": "The account and everything tied to it are permanently deleted"},
        401: {"model": ErrorResponse, "description": "Not authenticated: nothing is deleted"},
    },
)
async def delete_my_account(
    user: CurrentUserDep, service: Annotated[AccountService, Depends(get_account_service)]
) -> Response:
    """Permanently delete the account of the token, its API keys and its usage logs.

    A hard delete (the rows are removed, not switched off), and it cannot be undone. There is no
    id to give: the account is always the one the token belongs to, so nobody can delete someone
    else's. The token stops working at once, because its account no longer exists. What the person
    chose to keep (a saved CV, a job alert) goes with it.
    """
    await service.delete_account(user.id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.delete(
    "/me/saved-cv",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(_forget_analyses)],
    summary="Delete the CV saved in my account",
    responses={204: {"description": "Gone (also when there was none)"}},
)
async def delete_my_saved_cv(
    user: CurrentUserDep, vault: Annotated[VaultService, Depends(get_vault_service)]
) -> Response:
    """Remove the saved CV. Never behind the consent gate: a person can always take it back."""
    await vault.delete_cv(user.id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.delete(
    "/me/saved-jobs",
    status_code=204,
    response_class=Response,
    summary="Delete every posting I liked, applied to or hid",
    responses={204: {"description": "Gone (also when there was none)"}},
)
async def delete_my_saved_jobs(
    user: CurrentUserDep, vault: Annotated[VaultService, Depends(get_vault_service)]
) -> Response:
    """Empty the lists of the jobs page. Never behind the consent gate."""
    await vault.delete_jobs(user.id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.delete(
    "/me/alert",
    status_code=204,
    response_class=Response,
    summary="Delete my job alert and what it found",
    responses={204: {"description": "Gone (also when there was none)"}},
)
async def delete_my_alert(
    user: CurrentUserDep, vault: Annotated[VaultService, Depends(get_vault_service)]
) -> Response:
    await vault.delete_alert(user.id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
