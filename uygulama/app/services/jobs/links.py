"""Is the link of a listing alive? A listing whose posting is gone is not shown.

Three answers: ``ok`` (it answered with the posting), ``dead`` (the posting is gone) and
``unknown`` (many sites refuse robots with 403 or 429, or are slow: that says nothing, and the
listing is kept, marked).

A posting is **gone** when the page says 404 or 410, when it sends the reader somewhere else (a
closed posting is usually redirected to the careers page; redirects are not followed), or when the
page itself says the posting is closed ("no longer available", "ilan yayından kaldırıldı", ...), or
when the last day in its own data for search engines (``validThrough``) is over.
Only the first 256 KB of the page is asked for (``Range``), once, and nothing of it is kept.

**Time.** One page may take ``timeout`` seconds (3 by default), and all the pages of a search
together at most ``budget`` seconds (4): a page that has not answered by then is ``unknown``, so
one slow site cannot hold the whole search.

**LinkedIn** is asked for the public page of the posting, which needs no account. A site
that refuses (403, 429, a CAPTCHA) is not asked again: the answer is ``unknown``.
"""

import asyncio
import re
from collections.abc import Sequence
from datetime import date
from typing import Literal

from app.services.jobs.freshness import posted_on
from app.services.jobs.http import HttpClient, HttpError
from app.services.jobs.query_builder import linkedin_public_page

LinkState = Literal["ok", "dead", "unknown"]
_DEAD = {404, 410}
_MOVED = {301, 302, 303, 307, 308}
_READ = 262_144  # bytes of a page that are read for the words below (the head and the status)
_RANGE = {"Range": f"bytes=0-{_READ - 1}"}
_VALID_THROUGH = re.compile(r'"validThrough"\s*:\s*"([^"]{8,40})"')
DEFAULT_TIMEOUT = 3.0
DEFAULT_BUDGET = 4.0
CLOSED_WORDS = (
    "no longer available",
    "no longer accepting applications",
    "no longer open",
    "job has expired",
    "job is closed",
    "position has been filled",
    "posting has expired",
    "posting is closed",
    "this job has been closed",
    "ilan yayından kaldırıl",
    "ilanın süresi dol",
    "ilan süresi dol",
    "başvurulara kapat",
    "başvuruya kapat",
    "ilan aktif değil",
    "ilan bulunamadı",
    "artık yayında değil",
    "ilan kapan",
    "ilan kapatıl",
    "başvurular sona er",
    "başvuru süresi dol",
    "başvuru süresi sona er",
    "not accepting applications",
    "applications are closed",
    "applications have closed",
    "position is closed",
    "job is no longer active",
)


class LinkChecker:
    def __init__(
        self,
        http: HttpClient,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        budget: float = DEFAULT_BUDGET,
        parallel: int = 5,
    ) -> None:
        self._http = http
        self._timeout = timeout
        self._budget = budget
        self._gate = asyncio.Semaphore(parallel)

    async def check_all(self, urls: Sequence[str]) -> list[LinkState]:
        """The state of every address, in order, within the time budget of one search."""
        if not urls:
            return []
        tasks = [asyncio.ensure_future(self.check(url)) for url in urls]
        _, late = await asyncio.wait(tasks, timeout=self._budget)
        for task in late:
            task.cancel()  # not answered in time: "unknown", the search goes on
        return [
            (
                task.result()
                if task.done() and not task.cancelled() and task.exception() is None
                else "unknown"
            )
            for task in tasks
        ]

    async def check(self, url: str) -> LinkState:
        if not await self._http.is_public_url(url):
            return "dead"  # not https, or an address inside the network: never touched, never shown
        async with self._gate:
            try:
                response = await self._http.request(
                    "GET",
                    linkedin_public_page(url) or url,
                    headers=_RANGE,
                    timeout=self._timeout,
                    max_bytes=_READ,
                )
            except HttpError:
                return "unknown"
        if response.status in _DEAD or response.status in _MOVED:
            return "dead"
        if not 200 <= response.status < 300:  # 206 (a part of the page) is an answer too
            return "unknown"
        return "dead" if says_closed(response.body) else "ok"


def says_closed(body: bytes) -> bool:
    """True when the page says that the posting is closed, in words or by its last day."""
    page = body.decode("utf-8", errors="ignore")
    return words_say_closed(page) or _last_day_is_over(page, date.today())


def words_say_closed(text: str) -> bool:
    """True when the text says, in English or Turkish, that the posting is closed."""
    folded = _fold(text)
    return any(_fold(words) in folded for words in CLOSED_WORDS)


def _last_day_is_over(page: str, today: date) -> bool:
    """Every ``validThrough`` of the page is in the past (a page may list other postings too)."""
    days = [day for found in _VALID_THROUGH.findall(page) if (day := posted_on(found))]
    return bool(days) and max(days) < today


def _fold(text: str) -> str:
    """Lower case that is the same for Turkish and English letters (İ, I, ı and i are all i)."""
    return text.replace("İ", "i").casefold().replace("\u0307", "").replace("ı", "i")
