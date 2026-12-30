"""The result of tailoring a CV to a job posting (S3-3): the CV to use, and how it came about."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.cv import CV
from app.schemas.optimization import OptimizedCV

TailoringStatus = Literal["optimized", "unchanged", "fallback"]
FallbackReason = Literal["hallucination", "rule_violation", "invalid_output"]


class TailoringResult(BaseModel):
    """What the tailoring loop hands back. ``cv`` is always safe to show.

    Attributes:
        status: ``optimized`` (a rewritten CV that passed every check), ``unchanged`` (the CV had
            nothing to rewrite, so no model was called) or ``fallback`` (the model could not
            produce a clean answer in the allowed attempts).
        cv: The CV to use: the tailored CV, or, for ``unchanged`` and ``fallback``, the original
            CV exactly as it was given. Never anything that was rejected.
        optimized: The model's accepted answer (with its trail of source bullets and keywords),
            or ``None`` for a fallback.
        attempts: How many times the model was asked (0 if it was not).
        warning: For a fallback, a message to show the user; otherwise ``None``.
        fallback_reason: For a fallback, why the last answer was rejected.
        fallback_items: How many items of an ``optimized`` CV went back to their original text
            because the tailored version had lost a number, a date, a skill of the summary or a
            section (the preservation check, S7-2): the summary, one position or one section
            each. A count only, never the text. ``0`` when nothing was lost.
        fallback_where: Which items went back to the original (S8-3): ``summary``,
            ``work_experience[1]`` (a position) or ``work_experience[1].bullet_points[0]`` (one
            sentence). Places only, never the text. Empty when ``fallback_items`` is 0 (or when
            the result was built without them).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: TailoringStatus
    cv: CV
    optimized: OptimizedCV | None = None
    attempts: int = Field(ge=0)
    warning: str | None = None
    fallback_reason: FallbackReason | None = None
    fallback_items: int = Field(default=0, ge=0)
    fallback_where: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _the_fields_agree(self) -> "TailoringResult":
        if self.status == "fallback":
            if not self.warning or self.fallback_reason is None:
                raise ValueError("a fallback needs a warning and a reason")
            if self.optimized is not None:
                raise ValueError("a fallback never carries the rejected answer")
            if self.attempts < 1:
                raise ValueError("a fallback means the model was asked at least once")
        else:
            if self.warning is not None or self.fallback_reason is not None:
                raise ValueError("only a fallback has a warning and a reason")
            if self.optimized is None:
                raise ValueError(f"status {self.status} needs the accepted answer")
        if self.fallback_where and len(self.fallback_where) != self.fallback_items:
            raise ValueError("fallback_where must name each item that fell back")
        if self.fallback_items and self.status != "optimized":
            raise ValueError("only an optimized CV can have items that fell back")
        if self.status == "unchanged" and self.attempts != 0:
            raise ValueError("an unchanged CV means the model was never asked")
        if self.status == "optimized" and self.attempts < 1:
            raise ValueError("an optimized CV means the model was asked at least once")
        return self
