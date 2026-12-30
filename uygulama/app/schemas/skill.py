"""A skill together with its canonical form (S2-3).

The CV and the job posting are parsed as the author wrote them ("K8s", "Yapay Zeka"). The
matching engine must not penalize a candidate for using another word for the same skill, so
every skill is also given a *canonical* form: equal canonical forms mean the same skill. The
original wording stays next to it, because the optimization step (Sprint 3) should mirror the
terminology the employer used.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SkillResolution = Literal["dictionary", "model", "unchanged"]

# The canonical form of a spoken-language requirement starts with this: it is not a skill.
LANGUAGE_CANONICAL_PREFIX = "language:"


class Skill(BaseModel):
    """A skill as written, next to the standard form it normalizes to.

    Attributes:
        original: The skill exactly as the CV or posting wrote it (only trimmed).
        canonical: Lowercase, trimmed standard form. Two skills with the same canonical form
            are the same skill. For a skill nothing is known about, it is the original
            lowercased: the skill is preserved, never replaced by something else.
        resolution: How the canonical form was found: ``dictionary`` (the local synonym
            list), ``model`` (a language model matched it to a standard name) or
            ``unchanged`` (no match: the original is kept).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    original: str = Field(min_length=1)
    canonical: str = Field(min_length=1)
    resolution: SkillResolution

    @field_validator("original")
    @classmethod
    def _original_is_trimmed(cls, value: str) -> str:
        if value != value.strip():
            raise ValueError("original must not have leading or trailing whitespace")
        return value

    @field_validator("canonical")
    @classmethod
    def _canonical_is_lowercase_and_trimmed(cls, value: str) -> str:
        if value != value.strip():
            raise ValueError("canonical must not have leading or trailing whitespace")
        if value != value.casefold():
            raise ValueError("canonical must be lowercase")
        return value
