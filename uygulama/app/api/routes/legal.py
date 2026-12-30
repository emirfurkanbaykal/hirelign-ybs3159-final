"""The facts of the privacy notice, for any interface (open: it is shown before signing in)."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import get_app_settings
from app.core.config import Settings
from app.schemas.legal import LegalInfo, Processor

router = APIRouter(prefix="/api/v1", tags=["legal"])

PROCESSORS = (
    Processor(
        name="OpenAI",
        purpose="Reading the CV and the job posting, scoring, rewriting, the cover letter",
        country="United States",
        receives="The text of the CV and of the job posting, for the request only",
    ),
)
MAIL_PROCESSOR = Processor(
    name="The e-mail provider of this server (SMTP)",
    purpose="Account e-mails and the job alert the person switched on",
    country="Depends on the provider",
    receives="The e-mail address and the text of the message",
)


@router.get("/legal", response_model=LegalInfo, summary="The facts of the privacy notice")
def legal(settings: Annotated[Settings, Depends(get_app_settings)]) -> LegalInfo:
    """Who processes the data, where to ask, what is kept and who else receives it.

    Open (no token): a privacy notice is shown before a person signs in or signs up.
    """
    processors = list(PROCESSORS)
    if settings.smtp_host:
        processors.append(MAIL_PROCESSOR)
    return LegalInfo(
        configured=bool(settings.data_controller_name and settings.data_controller_contact),
        data_controller_name=settings.data_controller_name,
        data_controller_contact=settings.data_controller_contact,
        policy_version=settings.privacy_policy_version,
        usage_log_retention_days=settings.max_retention_days,
        processors=processors,
    )
