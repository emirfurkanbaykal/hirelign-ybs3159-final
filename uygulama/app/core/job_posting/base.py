"""Interface of the job posting domain: turning pasted text into structured requirements."""

from typing import Protocol, runtime_checkable

from app.schemas.job_posting import JobPosting


@runtime_checkable
class JobPostingParser(Protocol):
    """Parses the raw text of a job posting into a validated :class:`JobPosting`."""

    async def parse(self, text: str) -> JobPosting:
        """Extract the candidate requirements from ``text``, and nothing else.

        The text is what the user pasted: it is never fetched from a job board. Company
        marketing, benefits and legal boilerplate are ignored, and nothing is added that the
        text does not state.

        Raises:
            JobPostingTextTooShortError: ``text`` is blank or too short to be a posting.
            JobPostingTextTooLongError: ``text`` exceeds the length limit.
            JobPostingNotAJobPostingError: ``text`` is not a job posting.
            JobPostingNoRequirementsError: The posting states no requirement at all.
            JobPostingExtractionFailedError: The model never returned a usable answer.
            LLMUnavailableError: The LLM provider could not be used (not retried here).
            LLMConfigurationError: The LLM request or credentials were rejected.
        """
        ...
