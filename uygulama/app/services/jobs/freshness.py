"""Old postings are not shown: the date on a posting must be inside the days the person asked for.

The model gives ``published`` as the date on the posting page, or null. A listing whose date is
older than ``posted_within_days`` is dropped, and so is one whose last day to apply is over. A
listing without a date is kept here: its page is checked (``links.py``). When the page cannot be
checked either (LinkedIn, Kariyer.net, ... are never asked), nothing says the posting is open:
``is_vouched_for`` puts it after the others.
"""

import re
from datetime import date, timedelta

from app.core.jobs import JobHit

_ISO = re.compile(r"(\d{4})-(\d{1,2})(?:-(\d{1,2}))?")
_DOTTED = re.compile(r"(\d{1,2})[./](\d{1,2})[./](\d{4})")  # 05.12.2026, Turkish order


def posted_on(text: str | None) -> date | None:
    """The date in ``published``, or None when there is none that can be read."""
    if not text:
        return None
    try:
        if found := _ISO.search(text):
            year, month, day = found.groups()
            return date(int(year), int(month), int(day or 1))
        if found := _DOTTED.search(text):
            day, month, year = found.groups()
            return date(int(year), int(month), int(day))
    except ValueError:
        return None
    return None


def drop_stale(hits: list[JobHit], days: int, today: date) -> list[JobHit]:
    """Listings dated inside the last ``days`` days, and listings without a date."""
    oldest = today - timedelta(days=days)
    kept: list[JobHit] = []
    for hit in hits:
        last_day = posted_on(hit.deadline)
        if last_day is not None and last_day < today:
            continue  # applications are over
        when = posted_on(hit.published)
        if when is None or oldest <= when <= today + timedelta(days=1):
            kept.append(hit)
    return kept


def is_vouched_for(hit: JobHit, *, page_ok: bool) -> bool:
    """Something says the posting is open: its page answered, or it carries a date (which
    ``drop_stale`` found recent)."""
    return page_ok or posted_on(hit.published) is not None or posted_on(hit.deadline) is not None
