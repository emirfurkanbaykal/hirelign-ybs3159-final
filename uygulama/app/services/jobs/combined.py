"""LinkedIn's public search and the web search together, as one source.

Both are asked at the same time. LinkedIn costs no tokens, so a thin result is widened there
(``widen``), never with another paid request.
"""

import asyncio
import logging

from app.core.jobs import JobHit, JobQuery, JobSource, JobSourceUnavailableError
from app.services.jobs.linkedin import LinkedInSource

logger = logging.getLogger(__name__)


class CombinedSource:
    def __init__(self, web: JobSource, linkedin: LinkedInSource) -> None:
        self._web = web
        self._linkedin = linkedin
        self.name = web.name

    async def search(self, query: JobQuery) -> list[JobHit]:
        """LinkedIn's postings first (they carry a date and a text), then the others.

        Raises:
            JobSourceNotConfiguredError: The web search has no key.
            JobSourceUnavailableError: The web search failed and LinkedIn has nothing either.
        """
        direct, web = await asyncio.gather(
            self._linkedin.search(query), self._web.search(query), return_exceptions=True
        )
        if isinstance(direct, BaseException):
            raise direct
        if isinstance(web, JobSourceUnavailableError) and direct:
            logger.warning("job_search_web_failed shown=linkedin listings=%d", len(direct))
            return direct
        if isinstance(web, BaseException):
            raise web
        return [*direct, *web]

    async def widen(self, query: JobQuery) -> list[JobHit]:
        return await self._linkedin.widen(query)
