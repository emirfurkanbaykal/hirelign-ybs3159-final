"""Interfaces of the cover letter: writing a draft, and writing a checked letter."""

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from app.core.phrasing import Language
from app.schemas.cover_letter import CoverLetterDraft, CoverLetterResult, LetterBrief
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.scoring import ScoringResult


@runtime_checkable
class CoverLetterGenerator(Protocol):
    """One attempt at the three paragraphs of a cover letter. Nothing is checked."""

    async def generate(
        self, cv: CV, brief: LetterBrief, *, feedback: Sequence[str] = ()
    ) -> CoverLetterDraft:
        """Ask the model for the paragraphs; ``feedback`` says why the last answer was rejected.

        Raises:
            LLMParsingError: The answer does not match the schema (or the model refused).
            LLMUnavailableError: The LLM provider could not be used.
            LLMConfigurationError: The LLM request or credentials were rejected.
        """
        ...


@runtime_checkable
class CoverLetterWriter(Protocol):
    """Writes a cover letter and hands back only what passed every check."""

    async def write(
        self,
        cv: CV,
        job: JobPosting,
        scoring: ScoringResult,
        *,
        original: CV | None = None,
        company_name: str | None = None,
        language: Language = "tr",
    ) -> CoverLetterResult:
        """Generate, check (including the hallucination validator), retry, or fall back.

        ``cv`` is the CV the letter is based on (the optimized one); ``original`` is the
        candidate's own CV the letter is checked against (``cv`` itself if omitted); ``scoring``
        says which skills of ``job`` ``cv`` has. A missing ``company_name`` makes the letter say
        "your organization". Only infrastructure errors raise.

        Raises:
            LLMUnavailableError: The LLM provider could not be used.
            LLMConfigurationError: The LLM request or credentials were rejected.
        """
        ...
