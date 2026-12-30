"""``POST /api/v1/site/contact``: the contact form of the promotional site, passed on to the CRM.

The browser never talks to the CRM: the key stays on this server. The message is neither stored
nor queued here (when the CRM cannot be reached the visitor is told so and tries again), and no
part of it is logged.
"""

import logging
import math
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response

from app.api.dependencies import get_app_settings, get_contact_limits
from app.core.config import Settings
from app.core.exceptions import ContactUnavailableError, RateLimitedError
from app.core.ratelimit import WindowLimits
from app.schemas.error import ErrorResponse
from app.schemas.site import ContactForm, ContactReceipt
from app.services.crm.client import UrllibCrmTransport

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/site", tags=["site"])

CRM_CONTACT = "/api/v1/contact"
CRM_WAIT_SECONDS = 60  # the window of the CRM's own limit
_UNAVAILABLE = "The message could not be delivered. Please try again later."

_ERRORS: dict[int | str, dict[str, Any]] = {
    422: {"model": ErrorResponse, "description": "A field is missing or not valid"},
    429: {"model": ErrorResponse, "description": "Too many messages (`rate_limited`)"},
    503: {"model": ErrorResponse, "description": "Not delivered (`contact_unavailable`)"},
}


@router.post(
    "/contact",
    response_model=ContactReceipt,
    status_code=201,
    summary="Send a message from the site",
    responses=_ERRORS,
)
async def send_contact(
    body: ContactForm,
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_app_settings)],
    limits: Annotated[WindowLimits, Depends(get_contact_limits)],
) -> ContactReceipt:
    """No sign-in. The answer holds the receipt number only."""
    wait = limits.hit(request.client.host if request.client else "unknown")
    if wait is not None:
        raise RateLimitedError(math.ceil(wait))
    if settings.crm_base_url is None or settings.engine_key is None:
        logger.warning("contact_not_delivered reason=not_configured")
        raise ContactUnavailableError(_UNAVAILABLE)
    crm = UrllibCrmTransport(
        settings.crm_base_url, settings.engine_key, settings.crm_timeout_seconds
    )
    try:
        reply = await crm.request("POST", CRM_CONTACT, body.model_dump())
    except OSError:
        logger.warning("contact_not_delivered reason=unreachable")
        raise ContactUnavailableError(_UNAVAILABLE) from None
    if reply.status == 429:
        raise RateLimitedError(CRM_WAIT_SECONDS)
    receipt = reply.body.get("receipt") if isinstance(reply.body, dict) else None
    if not 200 <= reply.status < 300 or not isinstance(receipt, str) or not receipt:
        logger.warning("contact_not_delivered status=%d", reply.status)
        raise ContactUnavailableError(_UNAVAILABLE)
    logger.info("contact_delivered")
    response.headers["Cache-Control"] = "no-store"
    return ContactReceipt(receipt=receipt)
