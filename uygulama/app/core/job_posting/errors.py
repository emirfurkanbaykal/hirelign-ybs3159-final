"""Domain errors of job posting parsing.

They extend :class:`app.core.exceptions.ParsingError`, so the global handlers answer them
with the standard JSON error body. Messages are safe to show to the user: they describe the
problem and the configured limits, never the posting text.
"""

from app.core.exceptions import ParsingError


class JobPostingParseError(ParsingError):
    """Base class: the job posting text could not be turned into structured requirements."""

    code = "job_posting_parse_error"
    http_status = 422


class JobPostingTextTooShortError(JobPostingParseError):
    """The text is empty or too short to be a job posting (checked before any LLM call)."""

    code = "job_posting_text_too_short"
    http_status = 422


class JobPostingTextTooLongError(JobPostingParseError):
    """The text exceeds the configured length limit (checked before any LLM call)."""

    code = "job_posting_text_too_long"
    http_status = 413


class JobPostingNotAJobPostingError(JobPostingParseError):
    """The text is not a job posting (a recipe, a CV, a blank page, ...): nothing was extracted."""

    code = "job_posting_not_a_job_posting"
    http_status = 422


class JobPostingNoRequirementsError(JobPostingParseError):
    """The text is a job posting, but it states no requirement the candidate can be matched on.

    Typical case: only company history, benefits and legal text were pasted. The user is asked
    to add the part that lists the qualifications. Never retried: asking the model again would
    only pressure it into inventing requirements.
    """

    code = "job_posting_no_requirements"
    http_status = 422


class JobPostingExtractionFailedError(JobPostingParseError):
    """The model kept returning unusable answers, even after retrying with feedback."""

    code = "job_posting_extraction_failed"
    http_status = 502
