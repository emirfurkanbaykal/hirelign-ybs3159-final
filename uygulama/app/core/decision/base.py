"""Interface of the traffic-light decision engine."""

from typing import Protocol, runtime_checkable

from app.core.phrasing import Language
from app.schemas.decision import DecisionResult, MatchStatus
from app.schemas.scoring import ScoringResult


@runtime_checkable
class DecisionMaker(Protocol):
    """Turns a score into a traffic-light state and a message. Nothing else."""

    def classify(self, score: int) -> MatchStatus:
        """The status of a score; a score outside 0 to 100 is clamped first.

        Raises:
            InvalidScoreError: ``score`` is not a whole number.
        """
        ...

    def decide(self, result: ScoringResult, *, language: Language = "tr") -> DecisionResult:
        """The status, color and message for a scoring result.

        Raises:
            InvalidScoreError: ``result`` is not a :class:`ScoringResult`.
        """
        ...
