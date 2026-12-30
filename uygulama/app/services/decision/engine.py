"""The traffic-light decision engine: a score in, a state and a message out.

Pure Python: no I/O, no model, no clock. It returns the state and the message and does nothing
else: it never starts the CV optimization and never touches the UI; whoever receives the result
acts on it.

Bands (thresholds come from ``app.core.config``; ``approved`` is the lowest green score)::

    score < locked_threshold                      -> LOCKED          RED     (0-64)
    locked_threshold <= score < approved_threshold -> WARNING_ACTIVE  YELLOW  (65-79)
    score >= approved_threshold                    -> APPROVED        GREEN   (80-100)

Every score lies in exactly one band, so there is no gap and no overlap at the boundaries.

A score within ``borderline_margin`` points (2) of a boundary is *borderline*: the score comes from
a model's reading of two texts, so a few points either way is within what a second reading can
change. The decision says which way (``up`` or ``down``) and the message calls the result
tentative. A score held at the ceiling by a missing critical skill is never "up": only that skill
can lift it, not a few points.
Defensive input handling: a score must be a whole number (anything else is rejected, ``bool``
included); a whole number outside 0 to 100 is clamped to the nearest end before the bands apply.
"""

import logging
from numbers import Integral

from app.core.config import APPROVED_THRESHOLD, LOCKED_THRESHOLD
from app.core.decision import InvalidScoreError
from app.core.phrasing import Language
from app.schemas.decision import COLOR_OF_STATUS, Borderline, DecisionResult, MatchStatus
from app.schemas.scoring import ScoringResult
from app.services.decision.messages import build_message

logger = logging.getLogger(__name__)

MIN_SCORE = 0
MAX_SCORE = 100
BORDERLINE_MARGIN = 2  # points: within this distance of a boundary a result is tentative
MAX_BORDERLINE_MARGIN = 7  # half of the narrowest band (yellow, 15 points), rounded down


def clamp_score(score: object) -> int:
    """``score`` as a whole number from 0 to 100.

    Raises:
        InvalidScoreError: ``score`` is not a whole number (a ``bool``, a float, ``None``, a
            string, NaN... are all rejected).
    """
    if isinstance(score, bool) or not isinstance(score, Integral):
        raise InvalidScoreError("The score must be a whole number")
    value = int(score)
    clamped = max(MIN_SCORE, min(MAX_SCORE, value))
    if clamped != value:
        logger.warning("decision_score_clamped original=%d clamped=%d", value, clamped)
    return clamped


class DecisionEngine:
    """Maps a score to RED / YELLOW / GREEN and writes the message for it."""

    def __init__(
        self,
        *,
        locked_threshold: int = LOCKED_THRESHOLD,
        approved_threshold: int = APPROVED_THRESHOLD,
        borderline_margin: int = BORDERLINE_MARGIN,
    ) -> None:
        """Create the engine.

        Args:
            locked_threshold: Scores below it are LOCKED.
            approved_threshold: Scores from it up are APPROVED.
            borderline_margin: How close (in points) to a boundary a score is borderline; 0 turns
                the flag off.

        Raises:
            ValueError: A threshold is not a whole number, or the bands would be empty or
                overlap (not ``1 <= locked < approved <= 100``), or the margin is not a whole
                number from 0 to 7.
        """
        for name, value in (("locked", locked_threshold), ("approved", approved_threshold)):
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"the {name} threshold must be a whole number")
        if not MIN_SCORE < locked_threshold < approved_threshold <= MAX_SCORE:
            raise ValueError("the thresholds must satisfy 0 < locked < approved <= 100")
        if isinstance(borderline_margin, bool) or not isinstance(borderline_margin, int):
            raise ValueError("the borderline margin must be a whole number")
        if not 0 <= borderline_margin <= MAX_BORDERLINE_MARGIN:
            raise ValueError(f"the borderline margin must be from 0 to {MAX_BORDERLINE_MARGIN}")
        self._locked = locked_threshold
        self._approved = approved_threshold
        self._margin = borderline_margin

    @property
    def locked_threshold(self) -> int:
        """Scores below this are LOCKED."""
        return self._locked

    @property
    def approved_threshold(self) -> int:
        """Scores from this up are APPROVED."""
        return self._approved

    @property
    def borderline_margin(self) -> int:
        """Within this many points of a boundary a score is borderline."""
        return self._margin

    def borderline(
        self, score: int, *, held_below_green: bool = False
    ) -> tuple[Borderline, int] | None:
        """Which way a few points would move ``score`` to another band, and how many points.

        ``held_below_green``: a missing critical skill holds the score under green (the scoring
        ceiling), so gaining a few points cannot move it up.
        """
        value = clamp_score(score)
        status = self.classify(value)
        up = {
            MatchStatus.LOCKED: self._locked - value,
            MatchStatus.WARNING_ACTIVE: None if held_below_green else self._approved - value,
        }.get(status)
        down = {
            MatchStatus.WARNING_ACTIVE: value - self._locked + 1,
            MatchStatus.APPROVED: value - self._approved + 1,
        }.get(status)
        options: list[tuple[Borderline, int]] = []
        if up is not None and up <= self._margin:
            options.append(("up", up))
        if down is not None and down <= self._margin:
            options.append(("down", down))
        return min(options, key=lambda option: option[1]) if options else None

    def classify(self, score: int) -> MatchStatus:
        """The status of ``score`` (clamped to 0-100 first)."""
        value = clamp_score(score)
        if value < self._locked:
            return MatchStatus.LOCKED
        if value < self._approved:
            return MatchStatus.WARNING_ACTIVE
        return MatchStatus.APPROVED

    def decide(self, result: ScoringResult, *, language: Language = "tr") -> DecisionResult:
        """The status, color and message for ``result``.

        Raises:
            InvalidScoreError: ``result`` is not a :class:`ScoringResult`.
        """
        if not isinstance(result, ScoringResult):
            raise InvalidScoreError("The decision needs the ScoringResult of the scoring step")
        score = clamp_score(result.score)
        status = self.classify(score)
        near = self.borderline(
            score,
            held_below_green=result.breakdown.ceiling_applied
            or result.breakdown.cap_applied
            or bool(result.missing_critical_skills),
        )
        logger.info(
            "decision status=%s score=%d critical_missing=%d borderline=%s",
            status.value,
            score,
            len(result.missing_critical_skills),
            near[0] if near else "-",
        )
        return DecisionResult(
            score=score,
            status=status,
            color_code=COLOR_OF_STATUS[status],
            user_message=build_message(status, score, result, language, borderline=near),
            optimization_unlocked=status is MatchStatus.APPROVED,
            borderline=near[0] if near else None,
        )
