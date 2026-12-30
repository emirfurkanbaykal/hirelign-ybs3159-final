"""The job search: find, clean, check the links, then a quick label (discovery) or a score (alert).

The steps, and why each exists:

1. **Search** with titles and skills only (``build_query``), never the CV.
2. **Tidy**: https only, a title, no repeats, no contact details; only deep links of postings from
   postings, never a list page (``query_builder.py``); only the place asked for; no posting
   dated before the days asked for (``freshness.py``).
3. **Check the links**: a posting that is gone (404, redirected, or its page says it is closed) is
   dropped (a dead link is a lie to the person). One that cannot be checked and has no date is
   shown after the others and marked: nothing says it is open.
   Fewer than ``MIN_RESULTS`` (5) left: the source is asked for more, once (``widen``).
4. Then one of two ways, by what the caller needs:

   * :meth:`JobSearchService.search` (the web search screen): **discovery**. At most
     ``MAX_RESULTS`` (15) listings, each with a three-step compatibility label made in the process
     (``precheck.py``): no posting parsing, no embeddings, no judge, no model call, no cost per
     listing.
   * :meth:`JobSearchService.search_scored` (the alert, which needs a number to compare with the
     person's minimum): the full analyzer on the short text of each listing, as before. The CV is
     normalized **once** for the whole search. A listing that cannot be scored is not given: the
     next one takes its place, and at most twice the asked number is scored.

The exact score and the traffic light of a posting (``APPROVED`` / ``WARNING_ACTIVE`` /
``LOCKED``) come from the full analysis, when the person picks a listing or sends the posting from
the browser extension.
"""

import asyncio
import logging
from dataclasses import replace
from datetime import date
from typing import Any, Protocol, runtime_checkable

from app.core.job_posting import JobPostingParseError
from app.core.jobs import JobHit, JobQuery, JobSource
from app.core.llm import LLMConfigurationError, LLMError
from app.core.phrasing import Language
from app.core.scoring.errors import ScoringError
from app.schemas.jobs import (
    MAX_RESULTS,
    JobListing,
    JobSearchRequest,
    JobSearchResponse,
)
from app.schemas.normalized import NormalizedCV
from app.services.jobs.freshness import drop_stale, is_vouched_for
from app.services.jobs.hits import tidy
from app.services.jobs.linkedin import SOURCE as LINKEDIN
from app.services.jobs.linkedin import WIDE_DAYS
from app.services.jobs.links import LinkChecker, LinkState, words_say_closed
from app.services.jobs.places import drop_other_places
from app.services.jobs.precheck import Compatibility, cv_terms, precheck
from app.services.jobs.query import build_query, keywords_of
from app.services.jobs.query_builder import is_kariyer_net, is_valid_corporate_job_url
from app.services.match.analyzer import MatchAnalyzer

logger = logging.getLogger(__name__)

MIN_RESULTS = 5  # fewer than this: the source is asked for more, once
_SCORE_PARALLEL = 3
_KARIYER_SLOTS = 3  # places kept for Kariyer.net in the pool, so a full pool never hides them


@runtime_checkable
class WideningSource(Protocol):
    """A source that can look further when a search found too little."""

    async def widen(self, query: JobQuery) -> list[JobHit]: ...


class JobSearchService:
    def __init__(
        self,
        source: JobSource,
        analyzer: MatchAnalyzer,
        checker: LinkChecker | None,
        *,
        min_snippet_chars: int,
    ) -> None:
        self._source = source
        self._analyzer = analyzer
        self._checker = checker
        self._min_chars = min_snippet_chars

    async def _collect(
        self, request: JobSearchRequest, skip_urls: frozenset[str]
    ) -> tuple[JobQuery, list[tuple[JobHit, LinkState]], int]:
        """The listings that are legal, in the place, fresh, new to the person and not dead."""
        query = build_query(
            request.cv,
            location=request.location,
            limit=min(request.limit, MAX_RESULTS),
            focus=request.focus,
            work_mode=request.work_mode,
            level=request.level,
            posted_within_days=request.posted_within_days,
        )
        found = await self._source.search(query)
        alive, dropped = await self._usable(found, query, skip_urls)
        if len(alive) < min(MIN_RESULTS, query.limit) and isinstance(self._source, WideningSource):
            # Too few: more of the same place, older ones too. Never a made-up or closed posting.
            more = await self._source.widen(query)
            wide = replace(query, posted_within_days=max(query.posted_within_days, WIDE_DAYS))
            have = {hit.url for hit, _ in alive}
            extra, left_out = await self._usable(more, wide, skip_urls | have)
            logger.info("job_search_widened had=%d added=%d", len(alive), len(extra))
            alive += extra
            dropped += left_out
        return query, alive, dropped

    async def _usable(
        self, found: list[JobHit], query: JobQuery, skip_urls: frozenset[str]
    ) -> tuple[list[tuple[JobHit, LinkState]], int]:
        """What of the found listings may be shown, with the state of each link."""
        hits, dropped = tidy(found)
        legal = [hit for hit in hits if is_valid_corporate_job_url(hit.url)]  # whatever the source
        dropped += len(hits) - len(legal)
        hits = legal
        in_place = drop_other_places(hits, query.location)  # Istanbul asked: no Bursa listings
        dropped += len(hits) - len(in_place)
        hits = in_place
        fresh = drop_stale(hits, query.posted_within_days, date.today())  # no old postings
        dropped += len(hits) - len(fresh)
        hits = [hit for hit in fresh if not words_say_closed(f"{hit.title} {hit.snippet or ''}")]
        dropped += len(fresh) - len(hits)
        # Listings the person already has are not checked or labelled again.
        hits = [hit for hit in hits if hit.url not in skip_urls]

        states = await self._link_states(hits)
        alive: list[tuple[JobHit, LinkState]] = [
            (hit, state) for hit, state in zip(hits, states, strict=True) if state != "dead"
        ]
        return alive, dropped + len(hits) - len(alive)

    async def search(
        self, request: JobSearchRequest, *, skip_urls: frozenset[str] = frozenset()
    ) -> JobSearchResponse:
        """Discovery: up to 15 listings with a quick label each; no model call per listing."""
        query, alive, dropped = await self._collect(request, skip_urls)
        terms = cv_terms(request.cv, request.focus)
        labelled: list[tuple[JobListing, tuple[bool, float]]] = []
        for hit, state in alive:
            found = precheck(terms, hit)
            open_first = is_vouched_for(hit, page_ok=state == "ok")
            labelled.append((_labelled_listing(hit, state, found), (open_first, found.rank)))
        labelled.sort(key=lambda pair: pair[1], reverse=True)  # stable: the source's order ties
        listings = _pool([item for item, _ in labelled], query.limit)
        dropped += len(alive) - len(listings)  # over the pool: left out, like a repeat
        return JobSearchResponse(
            source=self._source.name,
            keywords=keywords_of(query),
            location=query.location,
            listings=listings,
            dropped=dropped,
            unscored=0,
        )

    async def search_scored(
        self, request: JobSearchRequest, *, skip_urls: frozenset[str] = frozenset()
    ) -> JobSearchResponse:
        """The full analysis of each listing's short text (the alert needs a number)."""
        query, alive, dropped = await self._collect(request, skip_urls)

        # Only scored listings are given. One that cannot be scored makes room for the next one;
        # at most twice the asked number is scored (that is the cost).
        gate = asyncio.Semaphore(_SCORE_PARALLEL)
        normalized = await self._analyzer.normalize_cv(request.cv) if alive else None
        scored: list[JobListing] = []
        unscored = 0
        tried = 0
        cap = request.limit * 2
        pending = alive
        while len(scored) < request.limit and pending and tried < cap:
            take = min(request.limit - len(scored), cap - tried)
            batch, pending = pending[:take], pending[take:]
            tried += len(batch)
            done = await asyncio.gather(
                *(
                    self._scored(hit, state, normalized, request.language, gate)
                    for hit, state in batch
                )
            )
            for item in done:
                if item.score is None:
                    unscored += 1
                else:
                    scored.append(item)
        ordered = sorted(scored, key=lambda item: item.score or 0, reverse=True)
        return JobSearchResponse(
            source=self._source.name,
            keywords=keywords_of(query),
            location=query.location,
            listings=ordered,
            dropped=dropped,
            unscored=unscored,
        )

    async def _link_states(self, hits: list[JobHit]) -> list[LinkState]:
        """The state of each link. LinkedIn's own listings are not asked a second time."""
        states: list[LinkState] = ["ok" if _just_read(hit) else "unknown" for hit in hits]
        if self._checker is None:
            return states
        asked = [n for n, hit in enumerate(hits) if hit.source != LINKEDIN]
        answers = await self._checker.check_all([hits[n].url for n in asked])
        for n, state in zip(asked, answers, strict=True):
            states[n] = state
        return states

    async def _scored(
        self,
        hit: JobHit,
        state: LinkState,
        cv: NormalizedCV | None,
        language: Language,
        gate: asyncio.Semaphore,
    ) -> JobListing:
        base = _base(hit, state)
        text = "\n".join(part for part in (hit.title, hit.company, hit.snippet) if part)
        if cv is None or not hit.snippet or len(text) < self._min_chars:
            return JobListing(**base)
        async with gate:
            try:
                result = await self._analyzer.analyze_normalized(cv, text, language=language)
            except LLMConfigurationError:
                raise  # a fault of this installation: said, not hidden
            except (JobPostingParseError, LLMError, ScoringError):
                return JobListing(**base)  # this one cannot be scored; the others still can
        gaps = [gap.requirement for gap in result.scoring.breakdown.gaps][:3]
        return JobListing(
            **base,
            score=result.decision.score,
            color_code=result.decision.color_code,
            score_basis="snippet",
            top_gaps=gaps,
        )


def _base(hit: JobHit, state: LinkState) -> dict[str, Any]:
    return {
        "title": hit.title,
        "company": hit.company,
        "url": hit.url,
        "snippet": hit.snippet,
        "published": hit.published,
        "place": hit.place,
        "work_mode": hit.work_mode if hit.work_mode in ("remote", "hybrid", "onsite") else None,
        "source": hit.source,
        "link_status": "ok" if state == "ok" else "unknown",
    }


def _labelled_listing(hit: JobHit, state: LinkState, found: Compatibility) -> JobListing:
    """A discovery listing: the quick label, and no number."""
    return JobListing(
        **_base(hit, state),
        compatibility_label=found.label,
        compatibility_level=found.level,
        score_available=True,
    )


def _just_read(hit: JobHit) -> bool:
    """Its public LinkedIn page answered a moment ago, with the text of the posting."""
    return hit.source == LINKEDIN and hit.snippet is not None


def _pool(ordered: list[JobListing], limit: int) -> list[JobListing]:
    """The best ``limit`` listings. Kariyer.net refuses the link check, which puts its listings
    last; a few of them keep a place, so a full pool never hides the site."""
    kept = [item for item in ordered if is_kariyer_net(item.url)][: min(_KARIYER_SLOTS, limit)]
    urls = {item.url for item in kept}
    others = [item for item in ordered if item.url not in urls][: limit - len(kept)]
    urls |= {item.url for item in others}
    return [item for item in ordered if item.url in urls]
