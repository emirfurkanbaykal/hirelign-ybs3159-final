"""Job search domain contract: what is asked, what comes back, and the errors. No provider code.

A *source* is anything that can answer a search with job listings (an aggregator's API, a web
search). The search is made of **job titles and skills only**: never a name, a contact detail or
any other part of a CV that identifies a person.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar, Protocol

from app.core.exceptions import BaseAppException


@dataclass(frozen=True)
class JobQuery:
    """What is searched for. Titles first (what the person did), then skills (what they know)."""

    titles: tuple[str, ...]
    skills: tuple[str, ...]
    location: str | None
    limit: int
    # The filters of the jobs page (review issue #6); the defaults ask for nothing in particular.
    work_mode: str = "any"  # any | remote | hybrid | onsite
    level: str = "any"  # any | intern | new_grad | junior | mid | senior
    posted_within_days: int = 30


@dataclass(frozen=True)
class JobHit:
    """One listing as a source gave it. ``url`` is where the posting lives (always shown)."""

    title: str
    url: str
    company: str | None = None
    snippet: str | None = None
    published: str | None = None
    source: str = ""
    place: str | None = None  # where the job is, as the posting says ("İstanbul", "Remote")
    work_mode: str | None = None  # remote | hybrid | onsite, when the posting says
    deadline: str | None = None  # the last day to apply, when the posting says


class JobSource(Protocol):
    """Anything that can search for jobs."""

    name: str

    async def search(self, query: JobQuery) -> list[JobHit]:
        """Listings for the query, as the source gave them (they are checked afterwards).

        Raises:
            JobSourceUnavailableError: The source did not answer, or answered nonsense.
            JobSourceNotConfiguredError: The source needs a key this installation does not have.
        """
        ...


class JobSearchError(BaseAppException):
    """Base class of the errors of the job search."""

    code = "job_search_error"
    http_status = 500


class JobSearchNoKeywordsError(JobSearchError):
    """The CV has neither a job title nor a skill to search with."""

    code = "job_search_no_keywords"
    http_status = 422


class JobSourceNotConfiguredError(JobSearchError):
    """The chosen source needs a key that this installation does not have (a fault to fix)."""

    code = "job_source_not_configured"
    http_status = 500


class JobSourceUnavailableError(JobSearchError):
    """The source did not answer, or answered in a way that cannot be used. Try again later."""

    code = "job_source_unavailable"
    http_status = 503
    headers: ClassVar[Mapping[str, str]] = MappingProxyType({"Retry-After": "30"})
