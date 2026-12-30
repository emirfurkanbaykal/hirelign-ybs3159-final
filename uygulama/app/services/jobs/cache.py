"""A short memory of searches: the same question within the next minutes is not asked again.

The key is made of what was searched (job titles, a few skills, the place and the filters), hashed;
it holds nothing that identifies a person. The value is the listings the source gave (titles,
addresses, short summaries). It lives in the memory of this process only, for ``ttl`` seconds, and
is bounded, so it cannot grow forever. Nothing is written to a disk or a database.
"""

import hashlib
import json
import time
from collections import OrderedDict
from collections.abc import Callable

from app.core.jobs import JobHit, JobQuery

DEFAULT_SIZE = 256


def search_key(query: JobQuery) -> str:
    """The same search gives the same key (case and spacing do not count)."""
    parts = {
        "titles": sorted(t.casefold() for t in query.titles),
        "skills": sorted(s.casefold() for s in query.skills),
        "location": (query.location or "").casefold(),
        "level": query.level,
        "work_mode": query.work_mode,
        "days": query.posted_within_days,
        "limit": query.limit,
    }
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


class SearchCache:
    """Listings per search, kept ``ttl`` seconds (0 turns the cache off)."""

    def __init__(
        self,
        ttl: float,
        *,
        size: int = DEFAULT_SIZE,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = ttl
        self._size = size
        self._clock = clock
        self._items: OrderedDict[str, tuple[float, tuple[JobHit, ...]]] = OrderedDict()

    def get(self, query: JobQuery) -> list[JobHit] | None:
        if self._ttl <= 0:
            return None
        key = search_key(query)
        found = self._items.get(key)
        if found is None:
            return None
        stored, hits = found
        if self._clock() - stored >= self._ttl:
            del self._items[key]
            return None
        self._items.move_to_end(key)
        return list(hits)

    def put(self, query: JobQuery, hits: list[JobHit]) -> None:
        """Keep a search that found something (an empty answer is asked again next time)."""
        if self._ttl <= 0 or not hits:
            return
        key = search_key(query)
        self._items[key] = (self._clock(), tuple(hits))
        self._items.move_to_end(key)
        while len(self._items) > self._size:
            self._items.popitem(last=False)

    def clear(self) -> None:
        self._items.clear()


_shared: dict[tuple[str, float], SearchCache] = {}


def shared_cache(minutes: float, source: str = "web_search") -> SearchCache:
    """The one cache of this process for this source and time to live."""
    key = (source, minutes * 60)
    if key not in _shared:
        _shared[key] = SearchCache(key[1])
    return _shared[key]
