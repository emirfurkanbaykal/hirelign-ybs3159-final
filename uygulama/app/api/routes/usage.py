"""Usage routes: how much of the quota the signed-in account has used."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import CurrentUserDep, get_usage_service
from app.schemas.accounts import UsageSummary
from app.schemas.error import ErrorResponse
from app.services.usage import UsageService

router = APIRouter(prefix="/api/v1/usage", tags=["usage"])


@router.get(
    "/me",
    response_model=UsageSummary,
    summary="My usage this month",
    responses={401: {"model": ErrorResponse, "description": "Not authenticated"}},
)
async def my_usage(
    user: CurrentUserDep, service: Annotated[UsageService, Depends(get_usage_service)]
) -> UsageSummary:
    """Tokens used this month (UTC) against the monthly quota of the signed-in account."""
    return await service.month_to_date(user.id)
