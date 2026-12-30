"""The sponsored card of a category (an ad slot), from a file the operator keeps.

Rules, held by tests:

* **By category, never by person.** The card depends only on the category page being looked at.
  Nothing about the CV, an analysis, the account or the person is read here or sent to the
  sponsor; the link carries no user value.
* **Always labelled** "Sponsorlu" (the label is fixed in the card model, it cannot be left out).
* **Empty by default.** Without ``SPONSORS_FILE`` there is no card. A broken file never breaks
  the page: it is logged (without its content) and no card is shown.
* **https only**, with a host, and no user name or password in the link.
* A sponsor never changes the order or the content of the questions.

The file is a JSON list: ``[{"category": "python", "title": "...", "provider": "...",
"description": "...", "url": "https://..."}]``. The first card of a category is the one shown.
Any query string in ``url`` (an affiliate id, say) belongs to the operator's agreement with the
sponsor; the app adds nothing to it.
"""

import json
import logging
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.schemas.interview import CategoryId, SponsorCard
from app.services.interview.pool import category_ids

logger = logging.getLogger(__name__)

MAX_SPONSORS = 50


class SponsorEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    category: CategoryId
    title: str = Field(min_length=1, max_length=120)
    provider: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=240)
    url: str = Field(min_length=10, max_length=500)

    @field_validator("url")
    @classmethod
    def _safe_url(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme != "https" or not parts.hostname:
            raise ValueError("a sponsor link is an https address with a host")
        if parts.username is not None or parts.password is not None:
            raise ValueError("a sponsor link carries no user name or password")
        return value


def parse_sponsors(raw: str) -> dict[str, SponsorCard]:
    """The first valid entry of each category; ``ValueError`` for a file that is not valid."""
    data = json.loads(raw)
    if not isinstance(data, list) or len(data) > MAX_SPONSORS:
        raise ValueError("the sponsors file is a list of at most 50 entries")
    cards: dict[str, SponsorCard] = {}
    known = set(category_ids())
    for item in data:
        try:
            entry = SponsorEntry.model_validate(item)
        except ValidationError as error:
            raise ValueError("a sponsor entry is not valid") from error
        if entry.category in known and entry.category not in cards:
            cards[entry.category] = SponsorCard(
                title=entry.title,
                provider=entry.provider,
                description=entry.description,
                url=entry.url,
            )
    return cards


@lru_cache(maxsize=8)
def _load(path: str, modified: float) -> dict[str, SponsorCard]:
    try:
        return parse_sponsors(Path(path).read_text("utf-8"))
    except (OSError, ValueError):  # json.JSONDecodeError is a ValueError
        logger.warning("sponsors_file_unusable")
        return {}


def sponsor_for(category: str, path: str | None) -> SponsorCard | None:
    """The card of a category, or ``None`` (no file, no entry, or an unusable file)."""
    if not path:
        return None
    try:
        modified = Path(path).stat().st_mtime
    except OSError:
        logger.warning("sponsors_file_unusable")
        return None
    return _load(path, modified).get(category)
