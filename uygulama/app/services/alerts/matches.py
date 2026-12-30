"""What a run of an alert keeps: new listings that fit well enough, newest first, a bounded list."""

from datetime import datetime

from app.schemas.jobs import JobListing
from app.schemas.vault import AlertMatch, AlertState


def known_urls(state: AlertState) -> frozenset[str]:
    """The addresses the alert already has (a listing is told once)."""
    return frozenset(match.url for match in state.matches)


def merge(state: AlertState, listings: list[JobListing], now: datetime, *, keep: int) -> AlertState:
    """Add the listings that are new and score at least the alert's minimum; keep the newest.

    A listing without a score is not told (there is nothing to say about how it fits). The matches
    the person has already seen stay, marked as seen, until newer ones push them out.
    """
    have = known_urls(state)
    minimum = state.settings.min_score
    fresh = [
        AlertMatch(
            title=item.title,
            company=item.company,
            url=item.url,
            score=item.score,
            color_code=item.color_code,
            published=item.published,
            found_at=now,
        )
        for item in listings
        if item.score is not None and item.score >= minimum and item.url not in have
    ]
    fresh.sort(key=lambda match: match.score, reverse=True)
    kept = (fresh + state.matches)[:keep]
    return state.model_copy(update={"matches": kept, "last_run_at": now, "last_status": "ok"})
