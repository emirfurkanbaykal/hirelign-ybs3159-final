"""The career status a person declares about themselves (F3-SPEC 2.4); it never leaves."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

CareerValue = Literal["seeking", "applied", "interviewing", "hired", "paused"]


class CareerWrite(BaseModel):
    """The declaration: one of five values, or ``null`` to take it back. The field is required."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: CareerValue | None


class CareerStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: CareerValue | None
    changed_at: datetime | None


class OnboardingStatus(BaseModel):
    """When the introduction of the panel was finished (the first time)."""

    model_config = ConfigDict(frozen=True)

    done_at: datetime
