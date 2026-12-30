"""What the vault keeps and shows: the status of a saved CV, and one job alert with its findings.

The alert is **one per account** (a cap on the cost). What is sealed in the vault is an
:class:`AlertState`: the settings, the listings found so far and when it last ran. The only thing
the database reads is when it is next due.
"""

import hashlib
from collections.abc import Iterable
from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    field_validator,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from app.schemas.decision import ColorCode
from app.schemas.decisions import SavedDecisions
from app.schemas.job_posting import JobPosting
from app.schemas.scoring import GapType

RunStatus = Literal["ok", "no_cv", "error", "mail_failed"]
MAX_MATCHES = 100
MAX_HOURS = 5  # the most any plan allows (see ``alerts_runs_per_day_*``)
DEFAULT_HOURS = (3,)  # an alert that never chose: one search at 03:00 Turkish time
MAX_SAVED_JOBS = 300  # the oldest hidden ones go first when there are more
JobStatus = Literal["liked", "applied", "hidden"]


class SavedCvStatus(BaseModel):
    """Does the account keep a CV, and since when."""

    model_config = ConfigDict(frozen=True)

    saved: bool
    updated_at: datetime | None = None


class AlertSettings(BaseModel):
    """What the person wants to be told about."""

    model_config = ConfigDict(extra="forbid")

    focus: str | None = Field(default=None, max_length=100, description="In their words.")
    location: str | None = Field(default=None, max_length=100, description="City or country.")
    min_score: int = Field(default=70, ge=0, le=100, description="Tell me from this score on.")
    enabled: bool = True
    # Hours of the day (0-23, Turkish time) when the alert is searched. Empty: ``DEFAULT_HOURS``.
    # The plan decides how many (checked by the route); each hour at most once.
    hours: list[int] = Field(default_factory=list, max_length=MAX_HOURS)
    # E-mail: only with the person's own tick (``email_consent``). It goes to the address of the
    # account (proved when the account was made), kept sealed in the vault.
    email_consent: bool = False

    @field_validator("focus", "location")
    @classmethod
    def _blank_is_nothing(cls, value: str | None) -> str | None:
        return (value or "").strip() or None

    @field_validator("hours")
    @classmethod
    def _hours_of_the_day(cls, value: list[int]) -> list[int]:
        if any(hour < 0 or hour > 23 for hour in value):
            raise ValueError("hours are 0 to 23")
        return sorted(set(value))

    @property
    def search_hours(self) -> list[int]:
        """The hours that count: the chosen ones, or the default for an alert that chose none."""
        return self.hours or list(DEFAULT_HOURS)

    @property
    def wants_email(self) -> bool:
        return self.enabled and self.email_consent


class AlertMatch(BaseModel):
    """One listing an alert found: where it is, how well the CV fits, and whether it is new."""

    model_config = ConfigDict(extra="forbid")

    title: str
    company: str | None = None
    url: str
    score: int = Field(ge=0, le=100)
    color_code: ColorCode | None = None
    published: str | None = None
    found_at: datetime
    new: bool = True
    # Told by e-mail (a scheduled search): the app does not list it again.
    mailed: bool = False


class AlertState(BaseModel):
    """The sealed body of an alert."""

    model_config = ConfigDict(extra="forbid")

    settings: AlertSettings
    matches: list[AlertMatch] = Field(default_factory=list, max_length=MAX_MATCHES)
    last_run_at: datetime | None = None
    last_status: RunStatus | None = None
    # How many listings the last scheduled search e-mailed (those are not listed in the app).
    last_sent: int = 0
    # When the person pressed "search now" in the last 24 hours (the extra searches are counted).
    manual_runs: list[datetime] = Field(default_factory=list, max_length=24)


class AlertView(AlertState):
    """What the API shows: the state and when the alert is next searched."""

    next_run_at: datetime | None = None
    new_count: int = 0
    # The plan's limits, so a screen need not guess them: how many hours the person may choose, and
    # how many presses of "search now" are left in the last 24 hours. ``None`` where not worked out.
    hours_limit: int | None = None
    manual_left: int | None = None


# --- the jobs page (review issue #6): what the person liked, applied to or hid --------------------


MAX_SNAPSHOT_ROWS = 60


class SavedRequirement(BaseModel):
    """One requirement as the snapshot keeps it: no evidence line, no similarity value."""

    model_config = ConfigDict(extra="forbid")

    requirement: str = Field(min_length=1, max_length=200)
    kind: Literal["mandatory", "preferred"]
    type: GapType
    status: Literal["matched", "near_miss", "level_unknown", "missing"]
    closest: str | None = Field(default=None, max_length=200)
    loss: int = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _the_fields_agree(self) -> "SavedRequirement":
        if not self.requirement.strip():
            raise ValueError("requirement must not be blank")
        if self.status in {"near_miss", "level_unknown"} and not (self.closest or "").strip():
            raise ValueError(f"status {self.status} needs closest")
        if self.status == "near_miss" and self.type not in {"skill", "options"}:
            raise ValueError("only a skill or a group of options can be a near miss")
        if self.status == "level_unknown" and self.type != "language":
            raise ValueError("only a spoken language can have an unknown level")
        if self.status == "matched" and self.loss != 0:
            raise ValueError("a matched requirement loses nothing")
        return self


class SavedExperience(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required_years: int | None = Field(default=None, ge=0, le=60)
    found_years: float | None = Field(default=None, ge=0, le=60)
    loss: int = Field(ge=0, le=100)


class SavedAnalysisWrite(BaseModel):
    """The panel's analysis as it was shown (the engine checks it agrees, never recomputes it)."""

    model_config = ConfigDict(extra="forbid")

    analysis_version: Literal[1]
    score: int = Field(ge=0, le=100)
    requirements: list[SavedRequirement] = Field(max_length=MAX_SNAPSHOT_ROWS)
    experience: SavedExperience

    @model_validator(mode="after")
    def _no_loss_above_the_room_left(self) -> "SavedAnalysisWrite":
        room = 100 - self.score
        if self.experience.loss > room or any(row.loss > room for row in self.requirements):
            raise ValueError("a loss cannot be above 100 minus the score")
        # A kept snapshot is read as it was saved: the formula may have changed since.
        if self.requirements and not isinstance(self, SavedAnalysis):
            _check_against_the_formula(self)
        return self


# A near miss earns part of a requirement (0 to just under 0.5); the snapshot does not carry the
# similarity, so the check keeps both ends and allows one point for the rounding.
_ROUNDING = 1


def _formula_score(
    snapshot: "SavedAnalysisWrite", high: dict[int, bool], flip: int | None = None
) -> int:
    """The formula's score for the statuses; ``high[i]`` is the credit end of an unmet row."""
    from app.core import config as app_config
    from app.schemas.matching import RequirementMatch
    from app.schemas.skill import Skill
    from app.services.scoring.experience import ExperienceEstimate
    from app.services.scoring.formula import score_matches
    from app.services.scoring.settings_config import scoring_config

    formula = scoring_config(app_config.get_settings())

    groups: dict[str, list[RequirementMatch]] = {"mandatory": [], "preferred": []}
    for index, item in enumerate(snapshot.requirements):
        skill = Skill(original=f"r{index}", canonical=f"r{index}", resolution="unchanged")
        if item.status == "matched" or index == flip:
            match = RequirementMatch(
                requirement=skill,
                candidate=skill,
                similarity=1.0,
                status="matched",
                method="exact",
            )
        else:
            similarity = formula.match_threshold - 1e-6 if high[index] else 0.0
            match = RequirementMatch(
                requirement=skill,
                candidate=skill,
                similarity=similarity,
                status="missing",
                method="semantic",
            )
        groups[item.kind].append(match)
    experience = snapshot.experience
    found = experience.found_years
    return score_matches(
        groups["mandatory"],
        groups["preferred"],
        required_years=experience.required_years,
        experience=ExperienceEstimate(years=found or 0.0, verifiable=found is not None),
        config=formula,
    ).score


def _check_against_the_formula(snapshot: "SavedAnalysisWrite") -> None:
    """The score must be one the formula can give for these statuses (K3-05).

    The losses are not recomputed: a loss depends on the similarity of every other near
    miss, which the snapshot does not carry, so only the score range (plus the room and the
    matched rule) is checked.
    """
    rows = snapshot.requirements
    everyone = range(len(rows))
    low = _formula_score(snapshot, dict.fromkeys(everyone, False))
    high = _formula_score(snapshot, dict.fromkeys(everyone, True))
    if not low - _ROUNDING <= snapshot.score <= high + _ROUNDING:
        raise ValueError("the score does not agree with the statuses of the requirements")


class SavedAnalysis(SavedAnalysisWrite):
    """The snapshot as kept: the date is the server's, set when the panel saves."""

    analyzed_at: datetime


class SavedJobWrite(BaseModel):
    """A listing as the person marks it: what the card shows, and the requirements as they were
    read (``posting``, for a tailored CV later). Never the posting's text."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=9, max_length=2000, pattern=r"^https://")
    title: str = Field(min_length=1, max_length=300)
    company: str | None = Field(default=None, max_length=200)
    place: str | None = Field(default=None, max_length=120)
    score: int | None = Field(default=None, ge=0, le=100)
    color_code: ColorCode | None = None
    status: JobStatus | None = None
    analysis: SavedAnalysisWrite | None = None
    posting: JobPosting | None = None

    @model_validator(mode="after")
    def _the_title_is_not_blank(self) -> "SavedJobWrite":
        if not self.title.strip():
            raise ValueError("title must not be blank")
        try:
            urlsplit(self.url)
        except ValueError:
            raise ValueError("url is not a valid address") from None
        return self


class SavedJob(BaseModel):
    """A kept entry. ``id`` and ``source`` are worked out; a list kept before F3 still opens."""

    # "ignore": the sealed body holds the worked-out ``id`` and ``source`` too.
    model_config = ConfigDict(extra="ignore")

    url: str
    title: str
    company: str | None = None
    place: str | None = None
    score: int | None = Field(default=None, ge=0, le=100)
    color_code: ColorCode | None = None
    status: JobStatus
    analysis: SavedAnalysis | None = None
    posting: JobPosting | None = None  # an entry kept before this field simply has none
    # What the model decided in the analysis (names of CV skills). Only in the sealed body and in
    # the person's own copy of their data: no list or detail shows it, nor the contract.
    decisions: SkipJsonSchema[SavedDecisions | None] = None
    saved_at: datetime
    applied_at: datetime | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def id(self) -> str:
        """16 hex characters of the address (never the address itself travels in a path)."""
        from app.services.jobs.hits import canonical_url

        return hashlib.sha256(canonical_url(self.url).encode()).hexdigest()[:16]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def source(self) -> str:
        """The main domain of the address, or ``unknown``."""
        from app.services.match.domain import registrable_domain

        host = urlsplit(self.url).hostname or ""
        name = registrable_domain(host) if host else "unknown"
        return name if "." in name else "unknown"


def _count_by_status(statuses: Iterable[JobStatus]) -> dict[str, int]:
    found = {"liked": 0, "applied": 0, "hidden": 0}
    for status in statuses:
        found[status] += 1
    return found


class SavedJobs(BaseModel):
    """Everything marked, newest first, as the vault keeps it."""

    model_config = ConfigDict(frozen=True)

    jobs: list[SavedJob] = Field(default_factory=list)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def counts(self) -> dict[str, int]:
        return _count_by_status(job.status for job in self.jobs)


class SavedJobView(BaseModel):
    """An entry as the lists show it: whether it has requirements, not the requirements."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    url: str
    title: str
    company: str | None = None
    place: str | None = None
    score: int | None = Field(default=None, ge=0, le=100)
    color_code: ColorCode | None = None
    status: JobStatus
    analysis: SavedAnalysis | None = None
    saved_at: datetime
    applied_at: datetime | None = None
    id: str
    source: str
    has_posting: bool


class SavedJobsView(BaseModel):
    """The lists of the panel, newest first, and the count per status (for the tabs)."""

    model_config = ConfigDict(frozen=True)

    jobs: list[SavedJobView] = Field(default_factory=list)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def counts(self) -> dict[str, int]:
        return _count_by_status(job.status for job in self.jobs)

    @classmethod
    def of(cls, saved: SavedJobs) -> "SavedJobsView":
        return cls(
            jobs=[
                SavedJobView(
                    **job.model_dump(exclude={"posting", "decisions"}),
                    has_posting=bool(job.posting),
                )
                for job in saved.jobs
            ]
        )
