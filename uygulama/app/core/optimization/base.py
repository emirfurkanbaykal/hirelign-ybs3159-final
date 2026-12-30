"""Interfaces of CV optimization: generating, tailoring (the loop) and the hallucination guard."""

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from app.core.phrasing import Language
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.optimization import OptimizedCV
from app.schemas.scoring import ScoringResult
from app.schemas.tailoring import TailoringResult


@runtime_checkable
class CVGenerator(Protocol):
    """One attempt at rewriting the experience of a CV for a job posting. Nothing is checked."""

    async def generate(
        self, cv: CV, job: JobPosting, scoring: ScoringResult, *, feedback: Sequence[str] = ()
    ) -> OptimizedCV:
        """Ask the model for a tailored version of ``cv`` for ``job``.

        ``feedback`` lines say why a previous answer was rejected; the model must fix exactly those
        problems. The answer is *not* checked here: whether it follows the rules and states
        nothing new is decided by the tailoring loop.

        Raises:
            LLMParsingError: The answer does not match the schema (or the model refused).
            LLMUnavailableError: The LLM provider could not be used (not retried here).
            LLMConfigurationError: The LLM request or credentials were rejected.
        """
        ...


@runtime_checkable
class CVTailor(Protocol):
    """Tailors a CV to a job posting, and hands back only what passed every check."""

    async def tailor(
        self, cv: CV, job: JobPosting, scoring: ScoringResult, *, language: Language = "tr"
    ) -> TailoringResult:
        """Generate, validate, and retry with feedback until the answer is clean.

        Never returns anything that was rejected: if the model cannot produce a clean answer
        within the allowed attempts, the result is the original CV, untouched, with a warning.
        Only infrastructure problems raise: they are not the model's fault and are not hidden.

        Raises:
            LLMUnavailableError: The LLM provider could not be used.
            LLMConfigurationError: The LLM request or credentials were rejected.
        """
        ...


@runtime_checkable
class HallucinationGuard(Protocol):
    """Blocks an optimized CV that states anything the original CV does not."""

    async def validate(self, original: CV, optimized: CV) -> None:
        """Compare the two CVs; return if ``optimized`` adds nothing.

        Raises:
            HallucinationError: ``optimized`` has a skill, tool, company, date or other fact
                that ``original`` does not have (the error lists every one).
        """
        ...

    async def validate_optimized(self, original: CV, optimized: OptimizedCV) -> None:
        """The same check for the model's :class:`OptimizedCV`, against ``original``.

        Raises:
            HallucinationError: See :meth:`validate`.
        """
        ...
