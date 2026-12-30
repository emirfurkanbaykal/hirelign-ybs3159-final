"""The OpenAI web search tool as a job source (the Responses API, called over plain HTTP).

**One request, one fallback** (``query_builder.py``): one request with a natural Turkish query
(``"<position>" iş ilanı <city> <year> başvuru``). Only when that gives fewer than
``FALLBACK_BELOW`` postings, a second request with the English one (``"<position>" job opening
<city> apply``); the postings of both are merged, each address once. When the place is a Turkish
province, the search is told so (``user_location``), which brings local results first.

**Every listing must be real and legal**: its address is the deep link of one posting
(``is_valid_corporate_job_url``: never a list page), and it is among the pages
the search read or cited, or the page itself answers (``links.py``). The model can write the title
and the summary; it cannot invent a posting. Contact details of recruiters are taken out of every
text.

**A short memory** (``cache.py``): the same search within the next minutes is answered from memory.

Only job titles, skills and a place are in the question. ``store`` is false: the provider is asked
not to keep the exchange.
"""

import json
import logging
import re
from typing import Any, Literal

from pydantic import SecretStr

from app.core.jobs import (
    JobHit,
    JobQuery,
    JobSourceNotConfiguredError,
    JobSourceUnavailableError,
)
from app.core.usage import UsageMeter
from app.services.jobs.boards import looks_like_posting
from app.services.jobs.cache import SearchCache
from app.services.jobs.hits import canonical_url
from app.services.jobs.http import HttpClient, HttpError
from app.services.jobs.links import LinkChecker
from app.services.jobs.places import drop_other_places, provinces_in
from app.services.jobs.query_builder import (
    BROADEN,
    FALLBACK_BELOW,
    SEARCH_SYSTEM_PROMPT,
    is_valid_corporate_job_url,
    scrub_contacts,
    search_plan,
)

logger = logging.getLogger(__name__)

_ENDPOINT = "https://api.openai.com/v1/responses"
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_LEVELS = {
    "intern": "internship (staj) positions",
    "new_grad": "new graduate or entry-level positions",
    "junior": "junior positions",
    "mid": "mid-level positions",
    "senior": "senior positions",
}
_MODES = {"remote": "remote", "hybrid": "hybrid", "onsite": "on-site (in the office)"}

Step = Literal["main", "fallback"]


class WebSearchSource:
    name = "web_search"

    def __init__(
        self,
        http: HttpClient,
        api_key: SecretStr | None,
        *,
        model: str,
        timeout: float,
        checker: LinkChecker | None = None,
        cache: SearchCache | None = None,
        meter: UsageMeter | None = None,
    ) -> None:
        self._http = http
        self._key = api_key.get_secret_value().strip() if api_key else ""
        self._model = model
        self._timeout = timeout
        self._checker = checker or LinkChecker(http)
        self._cache = cache
        self._meter = meter  # the request's meter: a search costs tokens too (E133)

    async def search(self, query: JobQuery) -> list[JobHit]:
        if not self._key:
            raise JobSourceNotConfiguredError(
                "OPENAI_API_KEY is not set. Put it in your local .env file (never in code)."
            )
        if self._cache is not None and (remembered := self._cache.get(query)) is not None:
            logger.info("job_search_cache hit=1 listings=%d", len(remembered))
            return remembered
        hits = drop_other_places(await self._step(query, "main"), query.location)
        if len(hits) < min(FALLBACK_BELOW, query.limit):
            logger.info("job_search_fallback found=%d", len(hits))
            try:
                more = drop_other_places(await self._step(query, "fallback"), query.location)
            except JobSourceUnavailableError:
                if not hits:
                    raise
                more = []  # the first search found something: that is shown
            hits = _merged(hits, more)
        if self._cache is not None:
            self._cache.put(query, hits)
        return hits

    async def _step(self, query: JobQuery, step: Step) -> list[JobHit]:
        return await self._hits(await self._ask(query, step), step)

    async def _ask(self, query: JobQuery, step: Step) -> dict[str, Any]:
        plan = "; ".join(search_plan(query, step))
        where = f" in {query.location}" if query.location else ""
        roles = ", ".join(query.titles) or "the roles that fit these skills"
        question = f"Current open job postings for: {roles}{where}. Search with: {plan}"
        question += " Include postings on Kariyer.net when there are any."
        if query.skills:
            question += f" Related skills (hints only): {', '.join(query.skills[:3])}."
        if query.location:
            question += (
                f" Only postings located in {query.location} (remote ones are fine). Never fill"
                " the list with postings from other cities: fewer results is better."
            )
        if query.level in _LEVELS:
            question += f" Only {_LEVELS[query.level]}."
        if query.work_mode in _MODES:
            question += f" Only {_MODES[query.work_mode]} work."
        broaden = step == "fallback" and query.level == "any"
        body = {
            "model": self._model,
            "store": False,
            # No domain filter of the API (some models refuse it): the sources are in the plan and
            # the instructions, and the address check in code is the guarantee.
            "tools": [_tool(query)],
            # The model must search: left to choose, it sometimes answers from memory, and those
            # postings are old or closed. The pages the search read come back as "sources".
            "tool_choice": "required",
            "include": ["web_search_call.action.sources"],
            "instructions": SEARCH_SYSTEM_PROMPT.format(
                limit=query.limit + 5,  # a few spare: some are dropped (a dead link, another city)
                broaden=BROADEN if broaden else "",
                days=query.posted_within_days,
            ),
            "input": question,
        }
        try:
            response = await self._http.request(
                "POST",
                _ENDPOINT,
                headers={"Authorization": f"Bearer {self._key}"},
                json_body=body,
                timeout=self._timeout,
            )
            data = response.json() if response.status == 200 else None
        except HttpError:
            raise JobSourceUnavailableError("The job source did not answer.") from None
        if response.status == 429 and b"insufficient_quota" in response.body:
            raise JobSourceUnavailableError(
                "The OpenAI account has no credit left, so the search could not be made."
            )
        if not isinstance(data, dict):
            raise JobSourceUnavailableError("The job source gave an answer that cannot be used.")
        self._count(data)
        return data

    def _count(self, data: dict[str, Any]) -> None:
        """Add what the provider says the search used, so the month's quota sees it."""
        if self._meter is None:
            return
        used = data.get("usage")
        used = used if isinstance(used, dict) else {}
        self._meter.add(
            model=self._model,
            input_tokens=_tokens(used.get("input_tokens")),
            output_tokens=_tokens(used.get("output_tokens")),
        )

    async def _hits(self, data: dict[str, Any], step: Step) -> list[JobHit]:
        text, cited = _text_and_citations(data)
        searches, sources = _searches_and_sources(data)
        cited |= sources  # a page the search itself read is as good as a citation
        items = _json_list(text)
        if items is None:
            logger.info(
                "job_search_answer step=%s listed=none searches=%d cited=%d chars=%d",
                step,
                searches,
                len(cited),
                len(text.strip()),
            )
            return []  # the model did not give a list: no listings, not an error
        hits: list[JobHit] = []
        uncited: list[JobHit] = []
        refused = 0
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("url"), str):
                continue
            try:
                key = canonical_url(item["url"])
                refuse = not is_valid_corporate_job_url(item["url"])
            except ValueError:
                refused += 1  # a broken address ("https://[::1/") is no listing (K3-21)
                continue
            if refuse:
                refused += 1  # a list page or not a posting address
                continue
            hit = JobHit(
                title=scrub_contacts(str(item.get("title") or "")) or "",
                url=item["url"],
                company=scrub_contacts(_str(item.get("company"))),
                snippet=scrub_contacts(_str(item.get("snippet"))),
                published=_str(item.get("published")),
                source=self.name,
                place=_str(item.get("place")),
                work_mode=_str(item.get("work_mode")),
                deadline=_str(item.get("deadline")),
            )
            (hits if key in cited else uncited).append(hit)
        # An address the search did not read is trusted only if the page itself answers in time:
        # a made-up address does not. A job platform that refuses robots (Kariyer.net, ...) is kept
        # when its address is one posting; it is marked "link not checked".
        states = await self._checker.check_all([hit.url for hit in uncited])
        hits.extend(
            hit
            for hit, state in zip(uncited, states, strict=True)
            if state == "ok" or (state == "unknown" and looks_like_posting(hit.url))
        )
        logger.info(
            "job_search_answer step=%s listed=%d searches=%d cited=%d refused=%d kept=%d",
            step,
            len(items),
            searches,
            len(cited),
            refused,
            len(hits),
        )
        return hits


def _tool(query: JobQuery) -> dict[str, Any]:
    """The web search tool; told the city when the place is a Turkish province (local results)."""
    tool: dict[str, Any] = {"type": "web_search"}
    if query.location and provinces_in(query.location):
        tool["user_location"] = {"type": "approximate", "country": "TR", "city": query.location}
    return tool


def _merged(first: list[JobHit], second: list[JobHit]) -> list[JobHit]:
    """The postings of both searches, the first one's first, each address once."""
    seen: set[str] = set()
    merged: list[JobHit] = []
    for hit in (*first, *second):
        key = canonical_url(hit.url)
        if key not in seen:
            seen.add(key)
            merged.append(hit)
    return merged


def _json_list(text: str) -> list[Any] | None:
    """The JSON list in the model's text, with or without a fence or a sentence around it."""
    clean = _FENCE.sub("", text.strip())
    for candidate in (clean, clean[clean.find("[") : clean.rfind("]") + 1]):
        try:
            value = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(value, list):
            return value
    return None


def _str(value: object) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _text_and_citations(data: dict[str, Any]) -> tuple[str, set[str]]:
    """The model's text, and the addresses the search cited (in their canonical form)."""
    parts: list[str] = []
    cited: set[str] = set()
    for output in data.get("output") or []:
        if not isinstance(output, dict) or output.get("type") != "message":
            continue
        for part in output.get("content") or []:
            if not isinstance(part, dict) or part.get("type") != "output_text":
                continue
            parts.append(str(part.get("text") or ""))
            for note in part.get("annotations") or []:
                if isinstance(note, dict) and note.get("type") == "url_citation":
                    url = note.get("url")
                    if isinstance(url, str):
                        try:
                            cited.add(canonical_url(url))
                        except ValueError:
                            continue  # a broken address cites nothing (K3-21)
    return "".join(parts), cited


def _tokens(value: object) -> int:
    return value if isinstance(value, int) and value > 0 else 0


def _searches_and_sources(data: dict[str, Any]) -> tuple[int, set[str]]:
    """How many web searches were made, and the pages they read (canonical form)."""
    searches = 0
    sources: set[str] = set()
    for output in data.get("output") or []:
        if not isinstance(output, dict) or output.get("type") != "web_search_call":
            continue
        searches += 1
        action = output.get("action")
        for source in (action.get("sources") or []) if isinstance(action, dict) else []:
            if isinstance(source, dict) and isinstance(source.get("url"), str):
                try:
                    sources.add(canonical_url(source["url"]))
                except ValueError:
                    continue  # a broken address is no source (K3-21)
    return searches, sources
