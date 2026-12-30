"""The result of scoring a CV against a job posting (S2-5).

Everything in a :class:`ScoringResult` comes from a deterministic calculation on the similarity
matches of S2-4. Nothing is written or guessed by a language model: ``breakdown`` holds every
number the score was made of, so the score can always be reproduced and explained.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

GapType = Literal["skill", "language", "options", "field_of_study"]


class SkillGap(BaseModel):
    """A requirement the CV does not meet, with the closest thing the CV does have.

    Attributes:
        requirement: The requirement in the employer's words.
        kind: ``mandatory`` (a critical skill) or ``preferred`` (an improvable point).
        closest: The most similar item of the CV (``None`` if there was nothing comparable).
        similarity: How similar that item is, 0.0 to 1.0 (below the matching threshold).
        type: ``skill``, ``language`` (a spoken language the CV lacks or has at a lower level),
            ``options`` (a group where one skill is enough: "Python / Java veya benzeri") or
            ``field_of_study`` (the department). Only a ``skill`` can be ticked as "I have it".
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    requirement: str
    kind: Literal["mandatory", "preferred"]
    closest: str | None = None
    similarity: float = Field(ge=0.0, le=1.0)
    type: GapType = "skill"


class ExperienceCheck(BaseModel):
    """How the years of experience entered the score.

    Attributes:
        required_years: The minimum the posting states (``None``: it states none).
        found_years: Years of work experience in the CV (``None``: not checked, see ``verified``).
        verified: ``False`` when the years could not be checked (the CV has jobs but none with a
            readable date); the score is then not reduced, because unreadable dates are not a
            shortage of experience.
        multiplier: What the score was multiplied by (1.0 = no reduction).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    required_years: int | None
    found_years: float | None
    verified: bool
    multiplier: float = Field(ge=0.0, le=1.0)


class ScoreBreakdown(BaseModel):
    """Every number the score was made of, in the order it was calculated.

    ``skill_score`` (weighted skill coverage; a near miss counts part of a requirement) minus
    ``critical_penalty`` and ``preferred_penalty`` (points for what is missing), times the
    experience multiplier, held under the ceiling while a critical skill is missing, capped when no
    mandatory skill is met, rounded: that is ``raw_score`` and ``score``.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    mandatory_total: int = Field(ge=0)
    mandatory_met: int = Field(ge=0)
    preferred_total: int = Field(ge=0)
    preferred_met: int = Field(ge=0)
    skill_score: float = Field(ge=0.0, le=100.0)
    critical_penalty: float = Field(ge=0.0)
    preferred_penalty: float = Field(
        default=0.0, ge=0.0, description="Points taken for missing preferred skills."
    )
    partial_credit: float = Field(
        default=0.0,
        ge=0.0,
        description="Requirements earned by near misses (similar skills under the threshold), "
        "counted in whole requirements: 0.4 is two fifths of one requirement.",
    )
    judge_matched: int = Field(
        default=0,
        ge=0,
        description="How many requirements were met only because the verified judge named a "
        "CV skill that satisfies them.",
    )
    experience: ExperienceCheck
    ceiling_applied: bool
    cap_applied: bool
    raw_score: float = Field(ge=0.0, le=100.0)
    gaps: list[SkillGap]


class ScoringResult(BaseModel):
    """How well a CV fits a job posting, and what is missing.

    Attributes:
        score: Whole number from 0 to 100.
        missing_critical_skills: Mandatory skills the CV lacks (employer's words). Each one
            lowers the score heavily.
        improvable_points: Preferred skills the CV lacks. Each one lowers the best possible
            score only slightly.
        rationale: A short explanation of the score, generated from the numbers.
        breakdown: The numbers behind the score.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    score: int = Field(ge=0, le=100)
    missing_critical_skills: list[str]
    improvable_points: list[str]
    rationale: str = Field(min_length=1)
    breakdown: ScoreBreakdown
    # Inside the server only (never in an answer or a contract): see ``met_by``.
    _met_by: dict[str, str] = PrivateAttr(default_factory=dict)

    @property
    def met_by(self) -> dict[str, str]:
        """For each requirement that is met, the CV's own name of what met it.

        The cover letter names a skill in the CV's words with it.
        """
        return dict(self._met_by)

    def with_met_by(self, met_by: dict[str, str]) -> "ScoringResult":
        """A copy that knows what met the requirements."""
        copy = self.model_copy()
        copy._met_by = dict(met_by)
        return copy
