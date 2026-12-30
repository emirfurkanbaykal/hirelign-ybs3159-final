"""What the language model returns when it reads a job posting text (LLM-facing schema).

Like ``cv_extraction.py``, the result has two parts on purpose: the model first states
*whether the text is a job posting at all* (``is_job_posting`` comes first, and structured
output keeps the schema order), and only then fills ``job_posting``. For a recipe, a CV or an
empty page the model answers ``is_job_posting=false`` and ``job_posting=null``, so there is
nothing to invent.
"""

from pydantic import Field, model_validator

from app.schemas.base import LLMSchemaModel
from app.schemas.job_posting import JobPosting


class JobPostingExtraction(LLMSchemaModel):
    """The result of reading a text that should be a job posting. First decide whether the
    text is a job posting at all, then extract its requirements."""

    is_job_posting: bool = Field(
        ...,
        description="True only if the text is a job posting, or a recognizable part of one "
        "(for example its requirements list). False for anything else, such as a recipe, "
        "article, CV, letter, or empty or meaningless text.",
    )
    job_posting: JobPosting | None = Field(
        default=None,
        description="The extracted requirements. Must be null when is_job_posting is false. "
        "Never create requirements from text that is not a job posting.",
    )

    @model_validator(mode="after")
    def _job_posting_is_required_for_a_job_posting(self) -> "JobPostingExtraction":
        if self.is_job_posting and self.job_posting is None:
            raise ValueError("job_posting must be provided when is_job_posting is true")
        return self
