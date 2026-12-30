"""When the alert is searched: the hours the person chose, on the Turkish clock (UTC+3)."""

from datetime import datetime, timedelta, timezone

TURKEY = timezone(timedelta(hours=3))  # Türkiye saati: fixed UTC+3 since 2016, no summer time


def next_slot(hours: list[int], now: datetime) -> datetime:
    """The first chosen hour strictly after ``now`` (UTC), counted on the Turkish clock."""
    local = now.astimezone(TURKEY)
    for day in (0, 1):
        for hour in sorted(hours):
            slot = (local + timedelta(days=day)).replace(
                hour=hour, minute=0, second=0, microsecond=0
            )
            if slot > local:
                return slot.astimezone(timezone.utc)
    raise ValueError("no hours")  # tomorrow is always later, so only an empty list gets here
