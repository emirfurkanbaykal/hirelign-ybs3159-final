"""Builds the job search, **for one request** (it shares the LLM meter of the request)."""

from app.core.config import Settings
from app.core.embeddings import EmbeddingProvider
from app.core.jobs import JobSource
from app.core.llm import ILLMProvider
from app.core.usage import UsageMeter
from app.services.job_posting import ReadingCache
from app.services.jobs.cache import shared_cache
from app.services.jobs.combined import CombinedSource
from app.services.jobs.http import HttpClient
from app.services.jobs.linkedin import LinkedInSource
from app.services.jobs.links import LinkChecker
from app.services.jobs.searcher import JobSearchService
from app.services.jobs.web_search import WebSearchSource
from app.services.match import build_match_analyzer


def build_link_checker(settings: Settings, http: HttpClient) -> LinkChecker:
    """The link check with the time limits of the settings."""
    return LinkChecker(
        http,
        timeout=settings.jobs_link_timeout_seconds,
        budget=settings.jobs_link_budget_seconds,
    )


def build_job_source(
    settings: Settings, http: HttpClient, meter: UsageMeter | None = None
) -> JobSource:
    """The source the settings choose (with the search memory of this process)."""
    web = WebSearchSource(
        http,
        settings.openai_api_key,
        model=settings.jobs_web_search_model,
        timeout=settings.jobs_timeout_seconds,
        checker=build_link_checker(settings, http),
        cache=shared_cache(settings.jobs_search_cache_minutes),
        meter=meter,
    )
    if not settings.jobs_linkedin_search:
        return web
    linkedin = LinkedInSource(
        http,
        timeout=settings.jobs_linkedin_timeout_seconds,
        cache=shared_cache(settings.jobs_search_cache_minutes, "linkedin"),
    )
    return CombinedSource(web, linkedin)


def build_job_search(
    settings: Settings,
    llm: ILLMProvider,
    embeddings: EmbeddingProvider,
    http: HttpClient,
    *,
    posting_cache: ReadingCache | None = None,
    source: JobSource | None = None,
    meter: UsageMeter | None = None,
) -> JobSearchService:
    """Source, link checker and the match analyzer, around ``llm`` (which counts the tokens).

    ``meter`` counts the tokens of the web search itself, which does not go through ``llm``.
    """
    return JobSearchService(
        source or build_job_source(settings, http, meter),
        build_match_analyzer(settings, llm, embeddings, posting_cache=posting_cache),
        build_link_checker(settings, http) if settings.jobs_check_links else None,
        min_snippet_chars=settings.jobs_min_snippet_chars,
    )
