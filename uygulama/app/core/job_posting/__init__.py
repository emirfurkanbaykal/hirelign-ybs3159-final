"""Job posting parsing domain contract: interface and errors. No LLM or provider code here."""

from app.core.job_posting.base import JobPostingParser
from app.core.job_posting.errors import (
    JobPostingExtractionFailedError,
    JobPostingNoRequirementsError,
    JobPostingNotAJobPostingError,
    JobPostingParseError,
    JobPostingTextTooLongError,
    JobPostingTextTooShortError,
)

__all__ = [
    "JobPostingExtractionFailedError",
    "JobPostingNoRequirementsError",
    "JobPostingNotAJobPostingError",
    "JobPostingParseError",
    "JobPostingParser",
    "JobPostingTextTooLongError",
    "JobPostingTextTooShortError",
]
