"""The route dependency for the month's token quota (E15, C-9) and one flight per person (F3)."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends

from app.api.dependencies import ConsentedUserDep, get_mine_flights, get_usage_service
from app.services.usage import UsageService
from app.services.usage.flights import UserFlights
from app.services.usage.quota import ensure_quota


async def require_quota(
    user: ConsentedUserDep,
    usage: Annotated[UsageService, Depends(get_usage_service)],
    flights: Annotated[UserFlights, Depends(get_mine_flights)],
) -> AsyncIterator[None]:
    """Put it in ``dependencies=`` of every endpoint that calls a model: 429 before the model.

    The person's flight is held for the whole request, so the quota is read and the cost written
    before a second request of the same person reads it (the same lock as analyze-mine).
    """
    async with flights.hold(str(user.id)):
        await ensure_quota(user.id, usage)
        yield
