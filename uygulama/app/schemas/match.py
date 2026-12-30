"""What the match endpoints take and give (card S5-5).

``/analyze`` takes a CV and the text of a job posting and gives the job as it was read, the score
with its gaps, and the traffic light. ``/optimize`` takes the CV and **the job as ``/analyze`` read
it** (not a score: the score is worked out again, see ``app.services.match``).
"""

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.phrasing import Language
from app.schemas.cv import CV
from app.schemas.decision import DecisionResult
from app.schemas.job_posting import JobPosting
from app.schemas.scoring import ScoringResult
from app.schemas.uplift import OptimizationOutcome

# A bound for the field itself; the parser has the real limit (``MAX_JOB_TEXT_CHARS``) and says so.
MAX_JOB_TEXT_FIELD = 200_000


class AnalyzeRequest(BaseModel):
    """A CV (the JSON of ``POST /api/v1/cv/parse``) and the text of a job posting, pasted."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    cv: CV
    job_text: str = Field(min_length=1, max_length=MAX_JOB_TEXT_FIELD)
    language: Language = Field(default="tr", description="The language of the messages.")


class AnalyzeResponse(BaseModel):
    """The baseline: how well the CV fits the job, what is missing, and what may be done next."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    job: JobPosting = Field(description="The posting as it was read. Send it back to /optimize.")
    scoring: ScoringResult
    decision: DecisionResult
    optimization_allowed: bool = Field(
        description="Always true: a CV can be tailored in every band. Kept for the clients that "
        "read it (decision.optimization_unlocked is true for green alone)."
    )


class OptimizeRequest(BaseModel):
    """The CV, and the job exactly as ``/analyze`` returned it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    cv: CV
    job: JobPosting
    company_name: str | None = Field(
        default=None, max_length=120, description="For the cover letter (the posting has none)."
    )
    language: Language = Field(default="tr", description="The language of the messages.")

    @field_validator("company_name")
    @classmethod
    def _nothing_blank(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class OptimizeSavedRequest(BaseModel):
    """A saved posting (by its id) to tailor the saved CV to. No CV, no score, no posting."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    job_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    language: Language = Field(default="tr", description="The language of the messages.")


class OptimizeResponse(BaseModel):
    """What the optimization gave, and the traffic light of the baseline.

    ``outcome.tailoring.status`` says what happened: ``optimized`` (a rewritten CV that passed
    every check, with the uplift and the cover letter), ``unchanged`` (nothing to rewrite) or
    ``fallback`` (the model could not give a clean answer: ``outcome.cv`` is then the original CV,
    exactly as it was sent, with a warning to show).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    decision: DecisionResult = Field(description="The traffic light of the baseline.")
    outcome: OptimizationOutcome
