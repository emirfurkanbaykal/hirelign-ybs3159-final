"""The result of re-scoring a tailored CV and measuring the improvement (S3-4)."""

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.cover_letter import CoverLetterResult
from app.schemas.cv import CV
from app.schemas.scoring import ScoringResult
from app.schemas.tailoring import TailoringResult


class StuffedKeyword(BaseModel):
    """A required keyword that the optimized CV repeats more than a real CV would.

    Attributes:
        keyword: The keyword in the employer's words.
        mentions: How many times it is named where it was found.
        allowed: How many times it could be named there without being suspicious (the limit, or
            what the original CV already had, whichever is higher).
        where: ``work_experience[0]``, ``summary``, ``skills``... or ``overall`` (density).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    keyword: str
    mentions: int = Field(ge=1)
    allowed: int = Field(ge=0)
    where: str


class StuffingReport(BaseModel):
    """The keyword-stuffing check of a tailored CV.

    Attributes:
        detected: ``True`` if any required keyword is repeated unnaturally.
        keywords: Every stuffed keyword.
        penalty: Points taken off the score for it (0 if nothing was found).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    detected: bool
    keywords: list[StuffedKeyword]
    penalty: int = Field(ge=0)

    @model_validator(mode="after")
    def _the_fields_agree(self) -> "StuffingReport":
        if self.detected != bool(self.keywords):
            raise ValueError("stuffing is detected exactly when keywords are listed")
        if not self.detected and self.penalty != 0:
            raise ValueError("no stuffing means no penalty")
        return self


class ScoreUpliftResult(BaseModel):
    """How much the tailored CV improved the match, in points.

    Both scores come from the same engine (the S2-5 formula on the S2-4 matches) with the same
    weights and the same reference date. ``delta`` is the plain difference in points, never a
    relative percentage: 50 to 60 is +10.

    Attributes:
        original_score: Score of the original CV, 0 to 100.
        optimized_score: Score of the tailored CV after the stuffing penalty, 0 to 100.
        delta: ``optimized_score - original_score``; negative if the CV got worse.
        score_before_penalty: The tailored CV's score before the stuffing penalty.
        stuffing: The keyword-stuffing check and its penalty.
        surfaced_skills: Skills added to the skills list because the candidate's own experience
            text names them (in the employer's words); empty if none or the step is off.
        optimized_scoring: The full scoring result of the tailored CV (what is still missing).
        message: A short sentence for the user.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    original_score: int = Field(ge=0, le=100)
    optimized_score: int = Field(ge=0, le=100)
    delta: int = Field(ge=-100, le=100)
    score_before_penalty: int = Field(ge=0, le=100)
    stuffing: StuffingReport
    surfaced_skills: list[str]
    optimized_scoring: ScoringResult
    message: str = Field(min_length=1)

    @model_validator(mode="after")
    def _the_numbers_agree(self) -> "ScoreUpliftResult":
        if self.delta != self.optimized_score - self.original_score:
            raise ValueError("delta must be optimized_score - original_score")
        if self.optimized_score != max(0, self.score_before_penalty - self.stuffing.penalty):
            raise ValueError(
                "optimized_score must be the score before the penalty minus the penalty"
            )
        if self.score_before_penalty != self.optimized_scoring.score:
            raise ValueError("score_before_penalty must be the score of optimized_scoring")
        return self


class OptimizationOutcome(BaseModel):
    """Everything the optimization pipeline hands back.

    Attributes:
        cv: The CV to use: the tailored CV (with surfaced skills) if the loop succeeded, otherwise
            the original CV untouched.
        tailoring: How the tailoring loop ended (``optimized``, ``unchanged`` or ``fallback``).
        baseline: The scoring result of the original CV (the gap analysis the tailoring used).
        uplift: The measured improvement; ``None`` unless the CV was actually optimized.
        cover_letter: The cover letter written for the optimized CV (``None`` unless the CV was
            optimized and letters are switched on).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    cv: CV
    tailoring: TailoringResult
    baseline: ScoringResult
    uplift: ScoreUpliftResult | None = None
    cover_letter: CoverLetterResult | None = None

    @model_validator(mode="after")
    def _uplift_only_for_an_optimized_cv(self) -> "OptimizationOutcome":
        if (self.tailoring.status == "optimized") != (self.uplift is not None):
            raise ValueError("an uplift exists exactly when the CV was optimized")
        if self.uplift is not None and self.uplift.original_score != self.baseline.score:
            raise ValueError("the uplift must start from the baseline score")
        if self.cover_letter is not None and self.uplift is None:
            raise ValueError("a cover letter is only written for an optimized CV")
        return self
