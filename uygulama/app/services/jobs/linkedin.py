"""LinkedIn's public job search (the pages it shows to a visitor who is not signed in).

One request gives a page of ten postings; the public page of each posting gives its text, so the
quick label has something to compare. Only a job title and a place are sent, never anything of the
CV that names a person, and no account or cookie is used.

**A refusal is an answer.** When LinkedIn says 429, 403 or 999, nothing more is asked in this
search: what was found is shown, and the rest of the search goes on. No block is worked around.
The texts are read one at a time with a pause, and the same search is answered from memory
(``cache.py``), so the site is asked little.
"""

import asyncio
import html
import logging
import re
from dataclasses import replace
from urllib.parse import urlencode

from app.core.jobs import JobHit, JobQuery
from app.services.jobs.cache import SearchCache
from app.services.jobs.http import HttpClient, HttpError
from app.services.jobs.links import says_closed
from app.services.jobs.places import fold, provinces_in
from app.services.jobs.query_builder import linkedin_posting_id, linkedin_public_page

logger = logging.getLogger(__name__)

SOURCE = "linkedin"
PAGE = 10  # postings on one page of the public search
WIDE_DAYS = 90
_SEARCH = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
_MODES = {"onsite": "1", "remote": "2", "hybrid": "3"}
_LEVELS = {"intern": "1", "new_grad": "2", "junior": "2,3", "mid": "3,4", "senior": "4"}
_TURKEY = frozenset({"turkiye", "turkey"})
PAUSE = 1.5  # seconds between two postings: asked faster, LinkedIn soon refuses
_TEXT_SECONDS = 20.0  # for the texts of all the postings together (the web search runs meanwhile)
_MAX_TEXT = 1500

_ITEM = re.compile(r"<li\b.*?</li>", re.DOTALL)
_LINK = re.compile(r'href="(https://[a-z.]*linkedin\.com/jobs/view/[^"?]+)')
_TITLE = re.compile(r'base-search-card__title"[^>]*>(.*?)</h3>', re.DOTALL)
_COMPANY = re.compile(r'base-search-card__subtitle"[^>]*>(.*?)</h4>', re.DOTALL)
_PLACE = re.compile(r'job-search-card__location"[^>]*>(.*?)</span>', re.DOTALL)
_DATE = re.compile(r'<time[^>]*datetime="(\d{4}-\d{2}-\d{2})"')
_BODY = re.compile(r"show-more-less-html__markup[^>]*>(.*?)</div>", re.DOTALL)
_TAG = re.compile(r"<[^>]*>")
# Where the requirements start: a long text is shown from there, not from the company's story.
_WANTED = re.compile(
    r"aranan nitelik|genel nitelik|aradığımız|beklenti|requirements|qualifications"
    r"|what we.{0,12}look|who you are|must have",
    re.IGNORECASE,
)


class LinkedInSource:
    name = SOURCE

    def __init__(
        self,
        http: HttpClient,
        *,
        timeout: float,
        cache: SearchCache | None = None,
        pause: float = PAUSE,
    ) -> None:
        self._http = http
        self._timeout = timeout
        self._cache = cache
        self._pause = pause

    async def search(self, query: JobQuery) -> list[JobHit]:
        """The first page of postings with their texts; empty when LinkedIn does not answer."""
        if self._cache is not None and (remembered := self._cache.get(query)) is not None:
            return remembered
        hits = await self._with_texts(await self._page(query, 0))
        if self._cache is not None:
            self._cache.put(query, hits)
        return hits

    async def widen(self, query: JobQuery) -> list[JobHit]:
        """More postings for a thin result: the next page, then older ones and every level. The
        place and the work mode the person chose stay."""
        found = await self._page(query, PAGE)
        wide = replace(
            query, level="any", posted_within_days=max(query.posted_within_days, WIDE_DAYS)
        )
        found += await self._page(wide, 0)
        return await self._with_texts(found)

    async def _page(self, query: JobQuery, start: int) -> list[JobHit]:
        words = next(iter((*query.titles, *query.skills)), "")
        if not words:
            return []
        params = {
            "keywords": words,
            "location": _where(query.location),
            "f_TPR": f"r{query.posted_within_days * 86_400}",
            "start": str(start),
        }
        if query.work_mode in _MODES:
            params["f_WT"] = _MODES[query.work_mode]
        if query.level in _LEVELS:
            params["f_E"] = _LEVELS[query.level]
        status, page = await self._get(f"{_SEARCH}?{urlencode(params)}")
        hits = parse_page(page) if status == 200 else []
        if query.work_mode in _MODES:  # LinkedIn filtered by it; the card does not repeat it
            hits = [replace(hit, work_mode=query.work_mode) for hit in hits]
        kept = [hit for hit in hits if _in_place(hit, query)]
        logger.info(
            "job_search_linkedin status=%d start=%d listed=%d kept=%d",
            status,
            start,
            len(hits),
            len(kept),
        )
        return kept

    async def _with_texts(self, hits: list[JobHit]) -> list[JobHit]:
        """Each posting once, with its text; one that LinkedIn says is closed is left out."""
        once = list({linkedin_posting_id(hit.url): hit for hit in reversed(hits)}.values())[::-1]
        if not once:
            return []
        gate = asyncio.Semaphore(1)
        refused = asyncio.Event()

        async def read(hit: JobHit) -> JobHit | None:
            async with gate:
                address = linkedin_public_page(hit.url)
                if refused.is_set() or address is None:
                    return hit
                status, page = await self._get(address)
                if status in (403, 429, 999):
                    refused.set()
                else:
                    await asyncio.sleep(self._pause)
            if status in (404, 410):
                return None
            if status != 200:
                return hit
            if says_closed(page.encode()):
                return None
            return replace(hit, snippet=posting_text(page))

        tasks = [asyncio.ensure_future(read(hit)) for hit in once]
        done, late = await asyncio.wait(tasks, timeout=_TEXT_SECONDS)
        for task in late:
            task.cancel()
        read_hits = [
            task.result() if task in done else hit for hit, task in zip(once, tasks, strict=True)
        ]
        return [hit for hit in read_hits if hit is not None]

    async def _get(self, url: str) -> tuple[int, str]:
        """The status and the page; status 0 when there was no answer."""
        try:
            response = await self._http.request("GET", url, timeout=self._timeout)
        except HttpError:
            return 0, ""
        return response.status, response.body.decode("utf-8", errors="ignore")


def parse_page(page: str) -> list[JobHit]:
    """The postings of one page of the public search."""
    hits: list[JobHit] = []
    for item in _ITEM.findall(page):
        link, title = _LINK.search(item), _text(_TITLE.search(item))
        if link is None or not title or linkedin_posting_id(link.group(1)) is None:
            continue
        date = _DATE.search(item)
        hits.append(
            JobHit(
                title=title,
                url=html.unescape(link.group(1)),
                company=_text(_COMPANY.search(item)),
                place=_text(_PLACE.search(item)),
                published=date.group(1) if date else None,
                source=SOURCE,
            )
        )
    return hits


def posting_text(page: str) -> str | None:
    """The posting's text; a long one starts at its requirements."""
    text = _text(_BODY.search(page))
    if text and len(text) > _MAX_TEXT and (wanted := _WANTED.search(text)):
        text = text[wanted.start() :]
    return text[:_MAX_TEXT] if text else None


def _text(found: re.Match[str] | None) -> str | None:
    if found is None:
        return None
    return " ".join(html.unescape(_TAG.sub(" ", found.group(1))).split()) or None


def _where(location: str | None) -> str:
    """The place as LinkedIn needs it: a Turkish province alone is read as a place elsewhere."""
    if not location:
        return "Türkiye"
    if provinces_in(location) and not _TURKEY & set(fold(location).split()):
        return f"{location}, Türkiye"
    return location


def _in_place(hit: JobHit, query: JobQuery) -> bool:
    """LinkedIn answers a place it does not know with postings from anywhere: those are left out."""
    if not hit.place or hit.work_mode == "remote":
        return True
    place = set(re.findall(r"\w+", fold(hit.place)))
    if not query.location:
        return bool(place & _TURKEY)
    wanted = set(re.findall(r"\w+", fold(query.location)))
    if provinces_in(query.location) or wanted & _TURKEY:
        wanted |= _TURKEY
    return bool(place & wanted)
