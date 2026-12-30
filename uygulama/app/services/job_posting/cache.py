"""A short memory of how a posting was read, so the same text is read once (S8-1).

A model, even at temperature 0, does not read the same posting the same way twice: one more or one
fewer requirement, a skill moved from "mandatory" to "preferred". That alone moved a score from 40
to 0 to 98 for one CV. The reading depends on the posting text and on nothing else, so the process
keeps it for a while and gives it back for the same text.

What is kept, and what is not (zero data retention):

* The key is a SHA-256 of the posting text (spaces inside a line collapsed) and the prompt
  version. The text itself is never stored.
* The value is the reading: the requirements the posting states. It holds nothing of any CV. The
  CV side (the skills, the match, the judge) is never kept here (see
  :mod:`app.services.match.decisions` for what a saved posting carries).
* It lives in the memory of the process only, nothing is written to a disk, at most ``max_entries``
  readings, each forgotten after ``ttl_seconds``. A restart empties it.
* A second, much smaller record keeps one whole number per text (how many requirements the last
  reading found), for the check "this reading found far fewer than the last one" (see
  :mod:`app.services.job_posting.plausibility`). No text, no skill name.
"""

import hashlib
import time
import unicodedata
from collections import OrderedDict
from collections.abc import Callable

from app.schemas.job_posting import JobPosting
from app.services.job_posting.prompts import PROMPT_VERSION

COUNTS_PER_ENTRY = 8  # the counts are tiny: they are kept for longer than the readings


def _without_invisible(text: str) -> str:
    """``text`` without format characters (category Cf: zero width, bidi, tags, soft hyphen)."""
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf" and ch != "\u034f")


def normalized_text(text: str) -> str:
    """No invisible characters, then NFC, spaces collapsed line by line: what the keys are made of.

    Line ends stay (blank lines do not count): the section headings are read from the lines, so a
    text on one line is read differently and must not share its reading with the good text.

    The order matters: "g" + zero width space + combining breve only joins into one letter once
    the invisible character between them is gone.
    """
    clean = unicodedata.normalize("NFC", _without_invisible(text))
    lines = (" ".join(line.split()) for line in clean.splitlines())
    return "\n".join(line for line in lines if line)


def reading_key(text: str) -> str:
    """The key of a posting text: the same lines give the same key, whatever the spacing."""
    normalized = normalized_text(text)
    return hashlib.sha256(f"{PROMPT_VERSION}\0{normalized}".encode()).hexdigest()


def requirement_count(posting: JobPosting) -> int:
    """How many requirements a reading found (mandatory, preferred and soft together)."""
    return len(posting.mandatory_skills) + len(posting.preferred_skills) + len(posting.soft_skills)


class ReadingCache:
    """The readings of the last postings, by the key of their text."""

    def __init__(
        self,
        *,
        max_entries: int,
        ttl_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Create the cache.

        Args:
            max_entries: At most this many readings are kept (the oldest unused one goes first).
            ttl_seconds: A reading is given back for this long after it was made.
            clock: Seconds that only grow; replaced in tests.

        Raises:
            ValueError: ``max_entries`` is below 1 or ``ttl_seconds`` is not above 0.
        """
        if max_entries < 1:
            raise ValueError("a reading cache holds at least one entry")
        if ttl_seconds <= 0:
            raise ValueError("the time to live must be above 0")
        self._max_entries = max_entries
        self._ttl = ttl_seconds
        self._clock = clock
        self._readings: OrderedDict[str, tuple[float, JobPosting]] = OrderedDict()
        self._counts: OrderedDict[str, int] = OrderedDict()

    def get(self, key: str) -> JobPosting | None:
        """A copy of the reading for ``key``, or ``None`` (never made, forgotten, or too old)."""
        entry = self._readings.get(key)
        if entry is None:
            return None
        made_at, posting = entry
        if self._clock() - made_at >= self._ttl:
            del self._readings[key]
            return None
        self._readings.move_to_end(key)
        return posting.model_copy(deep=True)

    def put(self, key: str, posting: JobPosting) -> None:
        """Keep a reading (a copy) and the number of requirements it found."""
        self._readings[key] = (self._clock(), posting.model_copy(deep=True))
        self._readings.move_to_end(key)
        while len(self._readings) > self._max_entries:
            self._readings.popitem(last=False)
        self._counts[key] = requirement_count(posting)
        self._counts.move_to_end(key)
        while len(self._counts) > self._max_entries * COUNTS_PER_ENTRY:
            self._counts.popitem(last=False)

    def last_count(self, key: str) -> int | None:
        """How many requirements the last reading of this text found (``None``: none yet)."""
        return self._counts.get(key)

    def __len__(self) -> int:
        return len(self._readings)

    def clear(self) -> None:
        """Forget everything."""
        self._readings.clear()
        self._counts.clear()
