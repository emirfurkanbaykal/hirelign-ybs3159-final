"""A small in-memory cache for embedding vectors (least recently used goes first).

The same skills ("python", "kubernetes", "teamwork") come back in almost every CV and posting.
Embedding them once and reusing the vector saves an API call and its latency each time. The
cache lives in the memory of the running process; it is bounded, so it cannot grow forever.
Vectors are stored read-only: nobody can change a vector that other requests share.
"""

from collections import OrderedDict

import numpy as np
from numpy.typing import NDArray


class EmbeddingCache:
    """Bounded least-recently-used cache of vectors."""

    def __init__(self, max_size: int) -> None:
        """Create the cache.

        Raises:
            ValueError: ``max_size`` is less than 1.
        """
        if max_size < 1:
            raise ValueError("max_size must be at least 1")
        self._max_size = max_size
        self._items: OrderedDict[str, NDArray[np.float32]] = OrderedDict()

    def get(self, key: str) -> NDArray[np.float32] | None:
        """The vector for ``key`` (marking it as recently used), or ``None``."""
        vector = self._items.get(key)
        if vector is not None:
            self._items.move_to_end(key)
        return vector

    def put(self, key: str, vector: NDArray[np.float32]) -> None:
        """Remember ``vector`` (a read-only copy); forget the oldest ones beyond the limit."""
        stored = np.array(vector, dtype=np.float32, copy=True)
        stored.setflags(write=False)
        self._items[key] = stored
        self._items.move_to_end(key)
        while len(self._items) > self._max_size:
            self._items.popitem(last=False)

    def __contains__(self, key: object) -> bool:
        return key in self._items

    def __len__(self) -> int:
        return len(self._items)

    def clear(self) -> None:
        """Forget everything."""
        self._items.clear()
