"""Models of the golden set file: ground-truth CV and job pairs with expected outcomes.

The golden set is the reference the matching and scoring engine (S2-4, S2-5) is measured
against. Every case holds a structured CV, a job posting as the user would enter it, and
the outcome a careful human reviewer expects: a score range, the critical skills that are
missing, and the traffic-light status.

Design notes:

* The CV uses the production schema (:class:`app.schemas.cv.CV`), so the cases stay valid
  as that schema evolves.
* A job posting is the user's input (title, company, free text). Its *annotations* are
  human labels (which skills are required) and are never given to the engine under test.
* Scores are ranges, because LLM-based scoring is not deterministic.
"""

import re
from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from app.schemas.cv import CV

# --- traffic light ------------------------------------------------------------------


class MatchStatus(str, Enum):
    """What the product does for a score band (see the traffic-light rules of the PRD)."""

    LOCKED = "LOCKED"  # red: optimization is locked
    WARNING_ACTIVE = "WARNING_ACTIVE"  # yellow: allowed, with a warning
    APPROVED = "APPROVED"  # green: allowed, highlighted


# Inclusive score bands. The decision engine (S2-6) will own the production constants; the
# golden set only needs them to keep its labels consistent.
STATUS_BANDS: dict[MatchStatus, tuple[int, int]] = {
    MatchStatus.LOCKED: (0, 64),
    MatchStatus.WARNING_ACTIVE: (65, 79),
    MatchStatus.APPROVED: (80, 100),
}
MAX_RANGE_WIDTH = 15  # a wider range says too little to be a useful label


def status_for_score(score: float) -> MatchStatus:
    """The status a score falls into."""
    if score < STATUS_BANDS[MatchStatus.WARNING_ACTIVE][0]:
        return MatchStatus.LOCKED
    if score < STATUS_BANDS[MatchStatus.APPROVED][0]:
        return MatchStatus.WARNING_ACTIVE
    return MatchStatus.APPROVED


class Scenario(str, Enum):
    """The situation a case exists to test (one primary scenario per case)."""

    PERFECT_MATCH = "perfect_match"  # everything required and preferred, plenty of experience
    STRONG_MATCH = "strong_match"  # all required skills, some preferred ones missing
    COMPLETE_MISMATCH = "complete_mismatch"  # a different field: no required skill present
    PARTIAL_MISSING_CRITICAL = "partial_missing_critical"  # strong, but one required skill missing
    TITLE_DIFFERS_SKILLS_MATCH = "title_differs_skills_match"  # other titles, same core skills
    CROSS_LANGUAGE_SYNONYMS = "cross_language_synonyms"  # same skills in Turkish and English
    BOUNDARY_BELOW_WARNING = "boundary_below_warning"  # several critical gaps: locked, far below 65
    BOUNDARY_ABOVE_APPROVED = "boundary_above_approved"  # just over the green threshold
    EXPERIENCE_GAP = "experience_gap"  # skills match, far too little experience
    ADJACENT_FIELD = "adjacent_field"  # neighbouring role: some skills carry over


# --- building blocks ----------------------------------------------------------------


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)


def _labels(value: Any) -> Any:
    """A plain string is shorthand for a label without aliases."""
    if isinstance(value, list | tuple):
        return [{"name": item} if isinstance(item, str) else item for item in value]
    return value


def _join_lines(value: Any) -> Any:
    """A list of lines is shorthand for a text with line breaks (easier to review in JSON)."""
    if isinstance(value, list | tuple):
        return "\n".join(value)
    return value


class SkillLabel(_Model):
    """A skill a job asks for, with the other ways it is written (Turkish, English, short)."""

    name: str = Field(min_length=1)
    aliases: tuple[str, ...] = ()

    @property
    def terms(self) -> tuple[str, ...]:
        """The name and all aliases."""
        return (self.name, *self.aliases)


SkillLabels = Annotated[tuple[SkillLabel, ...], BeforeValidator(_labels)]


class JobAnnotations(_Model):
    """Human labels for a job posting. They are ground truth, never input of the engine."""

    required_skills: SkillLabels = Field(min_length=1)
    preferred_skills: SkillLabels = ()
    min_years_experience: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _names_are_unique(self) -> "JobAnnotations":
        names = [label.name.casefold() for label in (*self.required_skills, *self.preferred_skills)]
        if len(names) != len(set(names)):
            raise ValueError("skill names must be unique within one job posting")
        return self


class JobInput(_Model):
    """A job posting as the user enters it: this is all the engine under test receives."""

    title: str = Field(min_length=1)
    company: str | None = None
    description: Annotated[str, BeforeValidator(_join_lines)] = Field(min_length=100)


class GoldenJob(JobInput):
    """A job posting plus the human labels that describe it."""

    annotations: JobAnnotations

    def to_input(self) -> JobInput:
        """The posting without its labels, as given to the engine."""
        return JobInput(title=self.title, company=self.company, description=self.description)


# --- cases --------------------------------------------------------------------------

_CASE_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class GoldenCase(_Model):
    """One CV and job pair with its expected outcome.

    Attributes:
        id: Stable kebab-case identifier used in reports.
        scenario: The situation this case tests.
        cv_language: Language the CV is written in.
        job_language: Language the job posting is written in.
        rationale: Why the expected values are what they are.
        cv: The structured CV.
        job: The job posting and its labels.
        expected_score_range: Inclusive ``[min, max]`` the score must fall into.
        expected_missing_critical_skills: Names (as in ``job.annotations.required_skills``)
            of required skills the CV lacks. Empty when none is missing.
        expected_status: The traffic-light status for the score range.
    """

    id: str
    scenario: Scenario
    cv_language: Literal["tr", "en"]
    job_language: Literal["tr", "en"]
    rationale: str = Field(min_length=30)
    cv: CV
    job: GoldenJob
    expected_score_range: tuple[int, int]
    expected_missing_critical_skills: tuple[str, ...]
    expected_status: MatchStatus

    @model_validator(mode="after")
    def _labels_are_coherent(self) -> "GoldenCase":
        if not _CASE_ID.match(self.id):
            raise ValueError(f"id {self.id!r} must be kebab-case (a-z, 0-9, hyphens)")

        low, high = self.expected_score_range
        if not 0 <= low <= high <= 100:
            raise ValueError(
                f"expected_score_range {[low, high]} must satisfy 0 <= min <= max <= 100"
            )
        if high - low > MAX_RANGE_WIDTH:
            raise ValueError(f"expected_score_range {[low, high]} is wider than {MAX_RANGE_WIDTH}")
        band_low, band_high = STATUS_BANDS[self.expected_status]
        if not (band_low <= low and high <= band_high):
            raise ValueError(
                f"expected_score_range {[low, high]} does not lie inside the "
                f"{self.expected_status.value} band {[band_low, band_high]}"
            )

        required = {label.name.casefold() for label in self.job.annotations.required_skills}
        missing = [name.casefold() for name in self.expected_missing_critical_skills]
        if len(missing) != len(set(missing)):
            raise ValueError("expected_missing_critical_skills must not repeat a skill")
        unknown = sorted(set(missing) - required)
        if unknown:
            raise ValueError(
                f"expected_missing_critical_skills not among the required skills: {unknown}"
            )
        return self


class GoldenSet(_Model):
    """The whole file."""

    schema_version: Literal[1]
    description: str = Field(min_length=20)
    synthetic: Literal[True]  # the file asserts that nothing in it comes from a real person
    cases: tuple[GoldenCase, ...]

    @model_validator(mode="after")
    def _ids_are_unique(self) -> "GoldenSet":
        ids = [case.id for case in self.cases]
        duplicates = sorted({case_id for case_id in ids if ids.count(case_id) > 1})
        if duplicates:
            raise ValueError(f"duplicate case ids: {duplicates}")
        return self

    def case(self, case_id: str) -> GoldenCase:
        """Return the case with this id.

        Raises:
            KeyError: If there is no such case.
        """
        for case in self.cases:
            if case.id == case_id:
                return case
        raise KeyError(case_id)
