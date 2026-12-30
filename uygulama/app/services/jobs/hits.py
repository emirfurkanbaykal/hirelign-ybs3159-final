"""Cleaning what a source gave: text without markup or contact details, one form of an address,
no repeats."""

import html
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.core.jobs import JobHit
from app.services.jobs.query_builder import linkedin_posting_id, scrub_contacts

_TAGS = re.compile(r"<[^>]*>")
_SPACES = re.compile(r"\s+")
_TRACKING = ("utm_", "fbclid", "gclid")
_TRACKING_KEYS = frozenset({"trk", "trackingid", "refid", "ebp"})
MAX_TITLE = 160
MAX_COMPANY = 120
MAX_SNIPPET = 1500


def plain(text: str | None, limit: int) -> str | None:
    """Text without tags, on one line, cut at ``limit``; ``None`` if nothing is left."""
    if not text:
        return None
    cleaned = _SPACES.sub(" ", html.unescape(_TAGS.sub(" ", text))).strip()
    return cleaned[:limit] or None


def canonical_url(url: str) -> str:
    """The address without tracking parameters and fragment (two forms of it are one listing)."""
    parts = urlsplit(url.strip())
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith(_TRACKING) and key.lower() not in _TRACKING_KEYS
    ]
    return urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), urlencode(query), "")
    )


def tidy(hits: list[JobHit]) -> tuple[list[JobHit], int]:
    """Only ``https`` listings with a title, each once. Returns them and how many were left out."""
    seen: set[str] = set()
    kept: list[JobHit] = []
    for hit in hits:
        title = plain(hit.title, MAX_TITLE)
        url = canonical_url(hit.url) if hit.url else ""
        key = linkedin_posting_id(url) or url  # www. and tr. are the same LinkedIn posting
        if not title or not url.startswith("https://") or key in seen:
            continue
        seen.add(key)
        kept.append(
            JobHit(
                title=scrub_contacts(title) or title,
                url=url,
                company=scrub_contacts(plain(hit.company, MAX_COMPANY)),
                snippet=scrub_contacts(plain(hit.snippet, MAX_SNIPPET)),
                published=plain(hit.published, 40),
                source=hit.source,
                place=plain(hit.place, 80),
                work_mode=hit.work_mode,
                deadline=plain(hit.deadline, 40),
            )
        )
    return kept, len(hits) - len(kept)
