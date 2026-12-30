"""The job search: listings that fit a CV, with the link of each posting and a first score."""

from app.services.jobs.factory import build_job_search, build_job_source
from app.services.jobs.http import HttpClient, HttpError, HttpResponse, UrllibClient
from app.services.jobs.searcher import JobSearchService

__all__ = [
    "HttpClient",
    "HttpError",
    "HttpResponse",
    "JobSearchService",
    "UrllibClient",
    "build_job_search",
    "build_job_source",
]
