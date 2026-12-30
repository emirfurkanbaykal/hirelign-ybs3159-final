"""Interface of the optimization pipeline: tailor a CV, then measure what it gained."""

from datetime import date
from typing import Protocol, runtime_checkable

from app.core.phrasing import Language
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.uplift import OptimizationOutcome


@runtime_checkable
class OptimizationRunner(Protocol):
    """Scores a CV, tailors it to a job posting, and re-scores the result."""

    async def run(
        self,
        cv: CV,
        job: JobPosting,
        *,
        company_name: str | None = None,
        language: Language = "tr",
        as_of: date | None = None,
    ) -> OptimizationOutcome:
        """Run the whole chain and return the CV to use, with its score, uplift and cover letter.

        ``company_name`` is the company the candidate applies to (the posting does not carry it);
        the cover letter, written only for a successfully optimized CV, says "your organization"
        without it.

        The original and the tailored CV are scored by the same engine with the same weights and
        the same reference date (``as_of``, today by default). Deciding whether a candidate *may*
        be optimized (the traffic-light status) is the caller's job.

        Raises:
            NoScorableRequirementsError: The posting has no mandatory or preferred skills.
            LLMUnavailableError: A provider could not be used.
            LLMConfigurationError: A provider request or credentials were rejected.
        """
        ...
