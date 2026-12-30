"""Job search domain contract (interface and errors). No provider code here."""

from app.core.jobs.base import (
    JobHit,
    JobQuery,
    JobSearchError,
    JobSearchNoKeywordsError,
    JobSource,
    JobSourceNotConfiguredError,
    JobSourceUnavailableError,
)

__all__ = [
    "JobHit",
    "JobQuery",
    "JobSearchError",
    "JobSearchNoKeywordsError",
    "JobSource",
    "JobSourceNotConfiguredError",
    "JobSourceUnavailableError",
]
