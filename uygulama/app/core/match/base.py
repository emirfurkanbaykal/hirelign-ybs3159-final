"""Interfaces of the two match workflows: what an endpoint calls."""

from datetime import date
from typing import Protocol, runtime_checkable

from app.core.phrasing import Language
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.match import AnalyzeResponse, OptimizeResponse


@runtime_checkable
class MatchAnalysis(Protocol):
    """Reads a job posting and scores a CV against it (S2-2 to S2-5)."""

    async def analyze(
        self, cv: CV, job_text: str, *, language: Language = "tr", as_of: date | None = None
    ) -> AnalyzeResponse:
        """The baseline: the job as read, the score with its gaps, the traffic light.

        Raises:
            JobPostingParseError: The text is not a usable job posting.
            NoScorableRequirementsError: The posting has no skills to score.
            LLMError: A model or embedding provider could not be used.
        """
        ...


@runtime_checkable
class MatchOptimization(Protocol):
    """Optimizes a CV for a job, whatever its score (S3-1 to S3-5)."""

    async def optimize(
        self,
        cv: CV,
        job: JobPosting,
        *,
        company_name: str | None = None,
        language: Language = "tr",
        as_of: date | None = None,
    ) -> OptimizeResponse:
        """Score the CV, tailor it, re-score it, write the letter.

        Raises:
            NoScorableRequirementsError: The posting has no skills to score.
            LLMError: A model or embedding provider could not be used.
        """
        ...
