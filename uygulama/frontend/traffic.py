"""The traffic light: what a score looks like, and which band it is in.

The backend decides (``decision.color_code``: it is also what opens or locks the optimization, and
its limits are settings of the installation). The page shows that color. The limits below are
only for a score that comes without one, and they are the backend's own defaults: a test keeps the
two in step.
"""

from dataclasses import dataclass
from typing import Final, Literal

ColorCode = Literal["RED", "YELLOW", "GREEN"]

RED_BELOW: Final[int] = 65  # 0-64 red: optimization locked
GREEN_FROM: Final[int] = 80  # 65-79 yellow, 80-100 green


@dataclass(frozen=True)
class Band:
    """How one band is shown. The words matter as much as the color: not everyone sees it."""

    code: ColorCode
    label: str
    badge_color: Literal["red", "orange", "green"]
    icon: str
    next_step: str


RED = Band(
    "RED",
    "Poor match",
    "red",
    "🔴",
    "Optimization is locked for this job. Work on the missing skills first, or look at "
    "another posting.",
)
YELLOW = Band(
    "YELLOW",
    "Possible match",
    "orange",
    "🟡",
    "You can optimize your CV for this job, but the gaps above will still show.",
)
GREEN = Band(
    "GREEN",
    "Strong match",
    "green",
    "🟢",
    "Your CV is ready to be optimized for this job.",
)

BANDS: Final[dict[str, Band]] = {band.code: band for band in (RED, YELLOW, GREEN)}


def band_for_score(score: int) -> Band:
    """The band of a score (0 to 100): red below 65, yellow below 80, green from 80."""
    if score < RED_BELOW:
        return RED
    if score < GREEN_FROM:
        return YELLOW
    return GREEN


def band_for(color_code: str | None, score: int) -> Band:
    """The color the backend gave, or (if there is none, or it is unknown) the score's own."""
    if color_code is not None and color_code in BANDS:
        return BANDS[color_code]
    return band_for_score(score)
