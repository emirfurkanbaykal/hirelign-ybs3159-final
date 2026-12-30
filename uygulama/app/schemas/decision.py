"""The traffic-light decision for a score (S2-6): a state, a color and a message.

The decision only *describes* what the product may do next. It never starts the CV optimization
and never touches a screen: whoever receives it (the API, the UI) acts on it.
"""

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class MatchStatus(str, Enum):
    """What the product does for a band of scores."""

    LOCKED = "LOCKED"  # red: the CV shows few of the required criteria
    WARNING_ACTIVE = "WARNING_ACTIVE"  # yellow: some required criteria are missing
    APPROVED = "APPROVED"  # green: most criteria appear (no band locks anything)


ColorCode = Literal["RED", "YELLOW", "GREEN"]
Borderline = Literal["up", "down"]

COLOR_OF_STATUS: dict[MatchStatus, ColorCode] = {
    MatchStatus.LOCKED: "RED",
    MatchStatus.WARNING_ACTIVE: "YELLOW",
    MatchStatus.APPROVED: "GREEN",
}


class DecisionResult(BaseModel):
    """The traffic-light decision for one score.

    Attributes:
        score: The score the decision is for (0 to 100, as clamped by the engine).
        status: ``LOCKED`` (< locked threshold), ``WARNING_ACTIVE`` or ``APPROVED``.
        color_code: The visual cue that belongs to the status: ``RED``, ``YELLOW`` or ``GREEN``.
        user_message: What to tell the person: firm, cautionary or motivational.
        optimization_unlocked: ``True`` only for ``APPROVED``. A flag for the caller; setting it
            starts nothing.
        borderline: ``"up"`` when a gain of a few points (``DecisionEngine.borderline_margin``)
            would move the score into the band above, ``"down"`` when a loss of a few points would
            move it into the band below, ``None`` otherwise. The score comes from a model's reading
            of two texts, so a result this close to a boundary is tentative: the message says so.
            Never ``"up"`` while a missing critical skill holds the score under green (only that
            skill can change it, not a few points).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    score: int = Field(ge=0, le=100)
    status: MatchStatus
    color_code: ColorCode
    user_message: str = Field(min_length=1)
    optimization_unlocked: bool
    borderline: Borderline | None = None

    @model_validator(mode="after")
    def _the_fields_agree(self) -> "DecisionResult":
        if self.color_code != COLOR_OF_STATUS[self.status]:
            raise ValueError(f"status {self.status.value} goes with {COLOR_OF_STATUS[self.status]}")
        if self.optimization_unlocked != (self.status is MatchStatus.APPROVED):
            raise ValueError("the optimization is unlocked exactly when the status is APPROVED")
        if self.borderline == "up" and self.status is MatchStatus.APPROVED:
            raise ValueError("there is no band above APPROVED")
        if self.borderline == "down" and self.status is MatchStatus.LOCKED:
            raise ValueError("there is no band below LOCKED")
        return self
