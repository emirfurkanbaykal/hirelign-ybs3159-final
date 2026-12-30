"""Interface of the scoring engine."""

from datetime import date
from typing import Protocol, runtime_checkable

from app.core.phrasing import Language
from app.schemas.normalized import NormalizedCV, NormalizedJobPosting
from app.schemas.scoring import ScoringResult


@runtime_checkable
class ScoringEngine(Protocol):
    """Scores a normalized CV against a normalized job posting."""

    async def score(
        self,
        job: NormalizedJobPosting,
        cv: NormalizedCV,
        *,
        language: Language = "tr",
        as_of: date | None = None,
    ) -> ScoringResult:
        """Calculate the score, the missing critical skills and the improvable points.

        The score is a deterministic calculation on the similarity matches; ``language`` only
        chooses the language of the rationale text. ``as_of`` is the day "Present" means in the
        CV (today by default).

        Raises:
            NoScorableRequirementsError: The posting has no mandatory or preferred skills.
            LLMUnavailableError: The embedding provider could not be reached.
            LLMConfigurationError: The embedding request or credentials were rejected.
        """
        ...
