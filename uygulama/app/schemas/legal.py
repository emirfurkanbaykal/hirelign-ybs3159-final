"""What a privacy screen must show: who processes the data, where to ask, and what is kept.

Served by ``GET /api/v1/legal`` so that no interface writes these facts in by hand: they come
from the settings of the server that actually runs, and change in one place.
"""

from pydantic import BaseModel, ConfigDict, Field


class Processor(BaseModel):
    """A service that receives personal data to do part of the work."""

    model_config = ConfigDict(frozen=True)

    name: str
    purpose: str
    country: str
    receives: str


class LegalInfo(BaseModel):
    """The facts of the privacy notice (aydınlatma metni) of this server.

    Attributes:
        configured: ``True`` when the operator named the data controller and a contact. When it
            is ``False`` (a development server) an interface must say that the notice is not
            complete, and must not be shown to real users.
        data_controller_name: Who runs this server (the data controller).
        data_controller_contact: Where a person sends a request about their data (KVKK art. 11,
            GDPR art. 15-22).
        policy_version: The privacy policy a person accepts before a CV is processed.
        usage_log_retention_days: How long the record of what an analysis cost is kept.
        stores_cv_text: Whether a CV is kept without the person asking (never).
        processors: Who else receives data, for what, and where.
    """

    model_config = ConfigDict(frozen=True)

    configured: bool
    data_controller_name: str | None
    data_controller_contact: str | None
    policy_version: str
    usage_log_retention_days: int = Field(ge=1)
    stores_cv_text: bool = False
    processors: list[Processor]
