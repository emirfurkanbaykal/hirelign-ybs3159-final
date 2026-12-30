"""A small limit on how often something may be tried (sign-in, sign-up, "forgot my password").

In memory, per process: it stops a script from guessing passwords or filling a mailbox, and costs
nothing. With several worker processes each has its own count (the limit is then per worker); a
shared store (Redis) is the next step for a public launch. Keys are hashed before they are kept, so
no address or name sits in memory in the clear.
"""

import hashlib
import time
from collections import defaultdict, deque
from collections.abc import Callable


class RateLimiter:
    """At most ``limit`` hits per ``window`` seconds for one key."""

    def __init__(
        self, limit: int, window: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._limit = limit
        self._window = window
        self._clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        """Count a hit; ``False`` when the key has used up its hits for this window."""
        digest = hashlib.sha256(key.encode()).hexdigest()
        now = self._clock()
        hits = self._hits[digest]
        while hits and now - hits[0] >= self._window:
            hits.popleft()
        if len(hits) >= self._limit:
            return False
        hits.append(now)
        if len(self._hits) > 10_000:  # a ceiling on memory: forget keys that have gone quiet
            for name in [n for n, h in self._hits.items() if not h or now - h[-1] >= self._window]:
                del self._hits[name]
        return True


class WindowLimits:
    """Several windows at once (for example 6 a minute and 60 an hour) for one key.

    A hit is counted in every window only when none of them is full: a refused try uses nothing
    up. Memory of the process; keys are hashed like :class:`RateLimiter`'s.
    """

    def __init__(
        self,
        windows: tuple[tuple[int, float], ...],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._windows = windows
        self._clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str) -> float | None:
        """Count a hit and give ``None``; or, when a window is full, the seconds to wait."""
        digest = hashlib.sha256(key.encode()).hexdigest()
        now = self._clock()
        hits = self._hits[digest]
        longest = max(window for _, window in self._windows)
        while hits and now - hits[0] >= longest:
            hits.popleft()
        wait = 0.0
        for limit, window in self._windows:
            inside = [moment for moment in hits if now - moment < window]
            if len(inside) >= limit:
                wait = max(wait, window - (now - inside[len(inside) - limit]))
        if wait > 0:
            return wait
        hits.append(now)
        if len(self._hits) > 10_000:  # a ceiling on memory: forget keys that have gone quiet
            for name in [n for n, h in self._hits.items() if not h or now - h[-1] >= longest]:
                del self._hits[name]
        return None
