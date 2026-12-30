"""What the job search takes and gives.

The request is a CV (the JSON of ``POST /api/v1/cv/parse``). Only its job titles and skills leave
the server, as a search; the answer says which words were searched, so nothing is hidden. Every
listing carries the link of the posting: the posting lives there, not here.

The search is a **discovery layer**: up to ``MAX_RESULTS`` listings, each with a three-step
compatibility label (no number). The exact score and the traffic light come from the full analysis
of a posting (the match step, or the browser extension).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.phrasing import Language
from app.schemas.cv import CV
from app.schemas.decision import ColorCode

MAX_RESULTS = 15  # the most listings one web search gives back
LinkStatus = Literal["ok", "unknown"]
CompatibilityLevel = Literal["low", "medium", "high"]
WorkMode = Literal["remote", "hybrid", "onsite"]
Level = Literal["intern", "new_grad", "junior", "mid", "senior"]


class JobSearchRequest(BaseModel):
    """A CV, and optionally a place and how many listings."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    cv: CV
    location: str | None = Field(default=None, max_length=100, description="City or country.")
    focus: str | None = Field(
        default=None,
        max_length=100,
        description="What the person looks for, in their words. It leads the search.",
    )
    limit: int = Field(
        default=MAX_RESULTS,
        ge=1,
        le=MAX_RESULTS,
        description="How many listings to give back (at most 15).",
    )
    language: Language = Field(default="tr", description="The language of the messages.")
    work_mode: WorkMode | Literal["any"] = Field(default="any", description="Remote, hybrid, ...")
    level: Level | Literal["any"] = Field(default="any", description="Seniority wanted.")
    posted_within_days: Literal[1, 3, 7, 14, 30, 60, 90] = Field(
        default=30, description="Only postings from the last N days."
    )


class JobListing(BaseModel):
    """One job: where it is, and a first, three-step hint of how well the CV fits it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str
    company: str | None = None
    url: str = Field(description="Where the posting lives (https). Always show it.")
    snippet: str | None = Field(default=None, description="The short text the source gave.")
    published: str | None = Field(default=None, description="Date as the source gave it.")
    place: str | None = Field(default=None, description="Where the job is, as the posting says.")
    work_mode: WorkMode | None = Field(default=None, description="When the posting says.")
    source: str = Field(description="Which source the listing came from.")
    link_status: LinkStatus = Field(
        description="ok: the link answered. unknown: it could not be checked (many sites refuse "
        "robots); a link that answered 'gone' is dropped, never listed."
    )
    compatibility_label: str | None = Field(
        default=None,
        description="'Çok Uyumlu' (high), 'Orta Uyumlu' (medium), 'Az Uyumlu' (low), or 'Düşük "
        "İlgi' (low, too little to go on). null only when score_available is false.",
    )
    compatibility_level: CompatibilityLevel | None = Field(
        default=None, description="low / medium / high: the label as a value; null with the label."
    )
    score_available: bool = Field(
        default=False,
        description="true: the listing has a compatibility label. false: nothing was computed: "
        "open the posting and use the browser extension for the analysis.",
    )
    manual_extension_required: bool = Field(
        default=False,
        description="true: its text is not read here; the person sends it with the extension.",
    )
    # Not given by the web search (a first look has no number). Kept for the full analysis paths
    # (the alert): there, a listing is scored from its short text.
    score: int | None = Field(default=None, ge=0, le=100)
    color_code: ColorCode | None = None
    score_basis: Literal["snippet"] | None = Field(
        default=None,
        description="snippet: an estimate from the short text only (the alert's scoring).",
    )
    top_gaps: list[str] = Field(default_factory=list, description="Up to three missing skills.")


class JobSearchResponse(BaseModel):
    """The listings (best hint first), and what was searched."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source: str
    keywords: list[str] = Field(description="The words that were searched (titles and skills).")
    location: str | None = None
    listings: list[JobListing]
    dropped: int = Field(description="Listings left out: a dead link, not https, or a repeat.")
    unscored: int = Field(
        default=0,
        description="Listings left out because they could not be scored. Always 0 in the web "
        "search (no listing is left out for that); kept for the alert's scoring path.",
    )
