"""What ``POST /api/v1/match/analyze-mine`` takes and gives (contract version 2).

The answer holds data only: the score, a label per requirement, the evidence line from the
candidate's own CV, the loss, and the posting as it was read.
Every sentence the person reads is written by the client.
"""

import ipaddress
import re
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.core.phrasing import Language
from app.schemas.evidence import VERSION_PATTERN
from app.schemas.job_posting import JobPosting
from app.schemas.scoring import GapType

ANALYZE_MINE_MIN_CHARS = 300
ANALYZE_MINE_MAX_CHARS = 15_000
ANALYZE_MINE_RAW_MAX_CHARS = 60_000
MAX_DOMAIN_CHARS = 253
DOMAIN_PATTERN = re.compile(r"^[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63})+$")
SPECIAL_DOMAINS = frozenset({"web", "unknown"})
MAX_TITLE_CHARS = 120
MAX_MINE_TEXT_CHARS = 120
MAX_MINE_TEXTS = 40
MineText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_MINE_TEXT_CHARS)
]

RequirementStatus = Literal["matched", "near_miss", "level_unknown", "missing"]
Band = Literal["red", "yellow", "green"]


class AnalyzeMineRequest(BaseModel):
    """The text of the posting the candidate opened, and where it came from (main domain only)."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    job_text: str = Field(max_length=ANALYZE_MINE_RAW_MAX_CHARS)
    source_domain: str = Field(max_length=MAX_DOMAIN_CHARS)
    language: Language = "tr"

    @field_validator("job_text")
    @classmethod
    def _length_after_whitespace_is_squeezed(cls, text: str) -> str:
        length = len(" ".join(text.split()))
        if not ANALYZE_MINE_MIN_CHARS <= length <= ANALYZE_MINE_MAX_CHARS:
            raise ValueError(
                f"job_text must be {ANALYZE_MINE_MIN_CHARS} to {ANALYZE_MINE_MAX_CHARS} "
                "characters once spaces are squeezed"
            )
        return text

    @field_validator("source_domain")
    @classmethod
    def _a_main_domain_only(cls, value: str) -> str:
        name = value  # case and a final dot are the business of registrable_domain
        if name in SPECIAL_DOMAINS:
            return name
        try:
            ipaddress.ip_address(name)
        except ValueError:
            pass
        else:  # an address is not a domain name (and a bare IPv6 holds ":"): it says nothing
            if ":" in name:
                raise ValueError("source_domain must be 'web', 'unknown' or a main domain name")
            return "unknown"
        if not DOMAIN_PATTERN.fullmatch(name) or name.rsplit(".", 1)[1].isdigit():
            raise ValueError("source_domain must be 'web', 'unknown' or a main domain name")
        return name


class MineModel(BaseModel):
    """Base of the answer's models: unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class MineJob(MineModel):
    """The posting as far as the panel needs it."""

    title: str | None = Field(max_length=MAX_TITLE_CHARS)


class MineRequirement(MineModel):
    """One requirement of the posting, how the candidate's bank answers it, what it costs."""

    requirement: str = Field(min_length=1)
    kind: Literal["mandatory", "preferred"]
    type: GapType
    status: RequirementStatus
    closest: str | None
    similarity: float = Field(ge=0.0, le=1.0)
    evidence: str | None
    loss: int = Field(ge=0)

    @model_validator(mode="after")
    def _the_fields_agree(self) -> "MineRequirement":
        if not self.requirement.strip():
            raise ValueError("requirement must not be blank")
        if self.status in {"near_miss", "level_unknown"} and not (self.closest or "").strip():
            raise ValueError(f"status {self.status} needs closest")
        if self.status == "near_miss" and self.type not in {"skill", "options"}:
            raise ValueError("only a skill or a group of options can be a near miss")
        if self.status == "level_unknown" and self.type != "language":
            raise ValueError("only a spoken language can have an unknown level")
        if self.status == "matched":
            if not (self.evidence or "").strip():
                raise ValueError("a matched requirement needs the evidence line")
            if self.loss != 0:
                raise ValueError("a matched requirement loses nothing")
        elif self.evidence is not None:
            raise ValueError("only a matched requirement has evidence")
        return self


class MineExperience(MineModel):
    """How the years of experience entered the score, and what they cost."""

    required_years: int | None = Field(ge=0)
    found_years: float | None = Field(ge=0.0)
    verified: bool
    multiplier: float = Field(gt=0.0, le=1.0)
    loss: int = Field(ge=0)

    @model_validator(mode="after")
    def _no_reduction_no_loss(self) -> "MineExperience":
        if self.multiplier >= 1.0 and self.loss != 0:
            raise ValueError("years that do not lower the score cost nothing")
        return self


class AnalyzeMineResponse(MineModel):
    """The score of the candidate's saved CV against the posting, requirement by requirement.

    ``evidence_version`` is the version of the saved CV (the name is kept from version 1);
    ``posting`` is the reading a tailored CV is made from (never the text of the posting).
    """

    schema_version: Literal[2]
    score: int = Field(ge=0, le=100)
    band: Band
    job: MineJob
    posting: JobPosting
    requirements: list[MineRequirement]
    experience: MineExperience
    evidence_version: str = Field(pattern=VERSION_PATTERN)
    cache_hit: bool
    unscored_requirements: list[MineText] = Field(default_factory=list, max_length=MAX_MINE_TEXTS)
    not_counted: list[MineText] = Field(default_factory=list, max_length=MAX_MINE_TEXTS)
    unscored_more_count: int = Field(default=0, ge=0, strict=True)
    not_counted_more_count: int = Field(default=0, ge=0, strict=True)
