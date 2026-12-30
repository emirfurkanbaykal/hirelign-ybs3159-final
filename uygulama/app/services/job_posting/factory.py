"""Builds the configured job posting parser."""

from app.core.config import Settings
from app.core.job_posting import JobPostingParser
from app.core.llm import ILLMProvider
from app.services.job_posting.cache import ReadingCache
from app.services.job_posting.parser import LLMJobPostingParser


def build_reading_cache(settings: Settings) -> ReadingCache | None:
    """The memory of posting readings the process shares, or ``None`` when it is switched off."""
    if settings.job_posting_cache_entries == 0:
        return None
    return ReadingCache(
        max_entries=settings.job_posting_cache_entries,
        ttl_seconds=settings.job_posting_cache_ttl_seconds,
    )


def build_job_posting_parser(
    settings: Settings, llm: ILLMProvider, *, cache: ReadingCache | None = None
) -> JobPostingParser:
    """Create the parser with the limits from ``settings`` around the injected ``llm``.

    ``cache`` is the memory of readings shared by the requests of one process (see
    :func:`build_reading_cache`); without it every text is read again.
    """
    return LLMJobPostingParser(
        llm,
        max_retries=settings.job_parse_max_retries,
        min_chars=settings.min_job_text_chars,
        max_chars=settings.max_job_text_chars,
        cache=cache,
        context_filter=settings.job_posting_context_filter,
    )
