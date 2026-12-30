"""Consent routes: where the signed-in user stands with the privacy policy, and accepting it."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.api.dependencies import AnalysisCacheDep, CurrentUserDep, get_auth_service
from app.schemas.auth import ConsentRequest, ConsentStatus, MarketingRequest
from app.schemas.error import ErrorResponse
from app.services.auth import AuthService

router = APIRouter(prefix="/api/v1/consent", tags=["consent"])

AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
_UNAUTHORIZED: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Not authenticated"}
}


@router.get(
    "/me",
    response_model=ConsentStatus,
    summary="My consent",
    responses=_UNAUTHORIZED,
)
async def my_consent(user: CurrentUserDep, auth: AuthServiceDep) -> ConsentStatus:
    """The policy version in force, the one this user accepted and when, and if they must accept."""
    return await auth.consent_status_of(user.id)


@router.put(
    "/me",
    response_model=ConsentStatus,
    summary="Accept the privacy policy",
    responses={
        **_UNAUTHORIZED,
        409: {"model": ErrorResponse, "description": "Not the policy version in force"},
    },
)
async def accept_policy(
    request: ConsentRequest, user: CurrentUserDep, auth: AuthServiceDep
) -> ConsentStatus:
    """Accept the policy in force (again, after it changed). The version and the time are kept.

    Only the version in force can be accepted: a client that shows an older text gets a 409.
    """
    return await auth.accept_policy(user.id, request.policy_version, request.marketing_opt_in)


@router.put(
    "/me/marketing",
    response_model=ConsentStatus,
    summary="Switch marketing messages on or off",
    responses=_UNAUTHORIZED,
)
async def set_marketing(
    request: MarketingRequest, user: CurrentUserDep, auth: AuthServiceDep
) -> ConsentStatus:
    """Marketing is a separate choice (E7): the explicit consent is not touched."""
    return await auth.set_marketing(user.id, request.allow)


@router.delete(
    "/me",
    response_model=ConsentStatus,
    summary="Take the explicit consent back",
    responses=_UNAUTHORIZED,
)
async def withdraw_consent(
    user: CurrentUserDep, auth: AuthServiceDep, analyses: AnalysisCacheDep
) -> ConsentStatus:
    """Wipe the CV data (saved CV, jobs, alert). The contact and marketing choice stay."""
    status = await auth.withdraw_consent(user.id)
    if analyses is not None:
        analyses.forget_user(str(user.id))  # the remembered analyses hold lines of the CV
    return status
