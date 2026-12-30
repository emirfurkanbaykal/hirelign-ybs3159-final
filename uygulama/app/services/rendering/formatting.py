"""How a CV's dates and links are written in the document."""

import re
from urllib.parse import urlparse

from app.core.phrasing import Language

_MONTHS: dict[Language, tuple[str, ...]] = {
    "en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
    "tr": ("Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"),
}
_PRESENT: dict[Language, str] = {"en": "Present", "tr": "Devam ediyor"}
_YEAR_MONTH = re.compile(r"^(\d{4})-(\d{2})$")
_DOMAIN = re.compile(r"^[\w-]+(\.[\w-]+)+(/\S*)?$", re.UNICODE)
_EN_DASH = "\u2013"


def format_date(value: str | None, language: Language) -> str | None:
    """``2022-09`` as ``Sep 2022``; a year and anything unrecognized stay as they are.

    ``Present`` is written in the language of the document.
    """
    if value is None or not value.strip():
        return None
    text = value.strip()
    if text == "Present":
        return _PRESENT[language]
    match = _YEAR_MONTH.match(text)
    if match and 1 <= int(match.group(2)) <= 12:
        return f"{_MONTHS[language][int(match.group(2)) - 1]} {match.group(1)}"
    return text


def date_range(
    start: str | None, end: str | None, language: Language, *, single: bool = False
) -> str | None:
    """``Sep 2022 – Present``; no date gives ``None``.

    A plain text must say which date is which, so the three shapes differ: both dates make a range
    (also when they are equal: ``2020 – 2020``), a start alone is open at the end (``Jun 2018 –``),
    and an end alone (a graduation year) stands bare (``2020``).

    ``single`` is for a project or a voluntary role, where one date is just its date: the CV
    printed "Feb 2026" and the parser stored it as the start, so it stands bare again.
    """
    first, last = format_date(start, language), format_date(end, language)
    if first and last:
        return f"{first} {_EN_DASH} {last}"
    if first:
        return first if single else f"{first} {_EN_DASH}"
    return last


def safe_href(value: str | None, *, email: bool = False) -> str | None:
    """A link target for ``value``, or ``None`` if it must not become a link.

    Only ``mailto:`` (for an e-mail address) and ``http(s)`` links are made; a bare domain gets
    ``https://``. Anything else (``javascript:``, ``data:``, a sentence) stays plain text.
    """
    if value is None or not value.strip():
        return None
    text = value.strip()
    if email:
        return (
            f"mailto:{text}"
            if re.fullmatch(r"[^@\s<>\"']+@[^@\s<>\"']+\.[^@\s<>\"']+", text)
            else None
        )
    parsed = urlparse(text)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return text if not re.search(r"[\s<>\"']", text) else None
    if not parsed.scheme or "." in parsed.scheme or _DOMAIN.match(text):
        return f"https://{text}" if _DOMAIN.match(text) and "@" not in text else None
    return None
