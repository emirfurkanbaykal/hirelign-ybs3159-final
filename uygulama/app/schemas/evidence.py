"""Evidence rows: one line of a saved CV that can answer a requirement of a posting.

The rows are derived from the CV by plain functions (``app.services.evidence``). Nothing here is
filled in by a model, and nothing here is stored.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

EvidenceSection = Literal[
    "skill",
    "soft_skill",
    "language",
    "work",
    "work_bullet",
    "project",
    "project_bullet",
    "technology",
    "education",
    "education_highlight",
    "certification",
    "leadership",
    "leadership_bullet",
]

ROW_ID_PATTERN = r"^[0-9a-f]{12}$"
VERSION_PATTERN = r"^[0-9a-f]{16}$"


class EvidenceModel(BaseModel):
    """Base of the evidence schemas: unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid")


class EvidenceRow(EvidenceModel):
    """One line of the CV: what it is about, and the sentence that shows it."""

    id: str = Field(pattern=ROW_ID_PATTERN)
    section: EvidenceSection
    label: str = Field(min_length=1, max_length=200)
    evidence: str = Field(min_length=1, max_length=600)
    parent: str | None = Field(default=None, pattern=ROW_ID_PATTERN)


class UnfoundField(EvidenceModel):
    """A field of study the CV text does not state word for word (F3-AC-69).

    It is not a row: it is never approved, never saved and never scored. It only tells the
    candidate what was read and left out. ``education_row_id`` is the education row it belonged
    to (``None`` if that line was left out too).
    """

    name: str = Field(min_length=1, max_length=200)
    education_row_id: str | None = Field(default=None, pattern=ROW_ID_PATTERN)
