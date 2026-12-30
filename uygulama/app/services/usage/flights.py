"""One model call at a time for each person (F3, C-9)."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager


class UserFlights:
    """One flight at a time for each person (memory of the process, nothing kept afterwards).

    Without it, several requests of one person could all read "tokens left" before any of them
    wrote its cost. A lock is dropped as soon as nobody holds or waits for it.
    """

    def __init__(self) -> None:
        self._locks: dict[str, tuple[asyncio.Lock, int]] = {}

    @asynccontextmanager
    async def hold(self, key: str) -> AsyncIterator[None]:
        lock, waiting = self._locks.get(key, (asyncio.Lock(), 0))
        self._locks[key] = (lock, waiting + 1)
        try:
            async with lock:
                yield
        finally:
            lock, waiting = self._locks[key]
            if waiting <= 1:
                del self._locks[key]
            else:
                self._locks[key] = (lock, waiting - 1)

    def __len__(self) -> int:
        return len(self._locks)
