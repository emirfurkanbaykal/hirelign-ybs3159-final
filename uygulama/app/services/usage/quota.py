"""The month's token quota: a person with no tokens left is refused before any model is asked."""

import uuid

from app.core.exceptions import QuotaExceededError
from app.services.usage.service import UsageService


async def ensure_quota(user_id: uuid.UUID, usage: UsageService) -> None:
    """Refuse (429 ``quota_exceeded``) a person who has no tokens left this month.

    Raises:
        QuotaExceededError: ``tokens_remaining`` is 0.
    """
    summary = await usage.month_to_date(user_id)
    await usage.end_read()  # no transaction stays open while the model thinks
    if summary.tokens_remaining == 0:
        raise QuotaExceededError
