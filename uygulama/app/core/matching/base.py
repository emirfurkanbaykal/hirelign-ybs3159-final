"""Interface of the semantic matching module."""

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from app.schemas.matching import RequirementMatch
from app.schemas.skill import Skill


@runtime_checkable
class RequirementMatcher(Protocol):
    """Finds, for each job requirement, its most similar item in the CV."""

    async def match(
        self,
        requirements: Sequence[Skill],
        candidates: Sequence[Skill],
        *,
        threshold: float | None = None,
    ) -> list[RequirementMatch]:
        """Map every requirement to its highest-scoring candidate.

        Returns one :class:`RequirementMatch` per requirement, in order. A requirement is
        ``matched`` when its best similarity reaches ``threshold`` (the configured threshold
        by default), otherwise ``missing``. Only pairs are compared: no overall score.

        Raises:
            ValueError: ``threshold`` is outside 0.0 to 1.0.
            LLMUnavailableError: The embedding provider could not be reached.
            LLMConfigurationError: The embedding request or credentials were rejected.
        """
        ...


@runtime_checkable
class RequirementJudge(Protocol):
    """Second look at requirements the similarity of names could not match.

    Embeddings compare names, so they miss a skill that is a *specific case* of a broader
    requirement ("CNN" for "image-based AI systems"). The judge asks, for the requirements still
    open, whether one CV skill meets them, and it may only answer with a skill of the CV.
    """

    async def judge(
        self, requirements: Sequence[Skill], candidates: Sequence[Skill]
    ) -> list[Skill | None]:
        """For each requirement, the CV skill that meets it, or ``None``.

        Returns one item per requirement, in order. It never raises because the model was
        unavailable or answered badly: the requirement simply stays open.
        """
        ...
