"""Lenient normalization of date strings found in CVs.

Dates stay *strings* in the CV schema: strict ``datetime`` parsing would make a whole
CV fail validation because of one unusual date. This module only *improves* a date
when it is sure what it means and otherwise returns the text unchanged. It never raises.

Recognized (English and Turkish):

* a year: ``2020`` -> ``2020``
* year and month: ``2020-01``, ``2020/1``, ``01/2020``, ``Jan 2020``, ``January, 2020``,
  ``Ocak 2020``, ``2020 Ocak`` -> ``2020-01``
* "still ongoing": ``Present``, ``current``, ``ongoing``, ``Devam ediyor``, ``Halen``,
  ``Günümüz`` -> ``Present``

Anything else (``Spring 2020``, ``2019 - 2021``, ``2020-01-15``, ``13/2020``) is kept
exactly as written.
"""

import re
import unicodedata

PRESENT = "Present"

_MIN_YEAR = 1900
_MAX_YEAR = 2100


def _fold(text: str) -> str:
    """Lowercase and strip accents so Turkish and English spellings compare equal.

    ``İ``/``ı`` both become ``i``, ``ş``→``s``, ``ğ``→``g``, ``ü``→``u``, and so on.
    """
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(char for char in decomposed if unicodedata.category(char) != "Mn")
    return stripped.lower().replace("ı", "i")


_MONTHS: dict[str, int] = {}
for _month, _names in enumerate(
    [
        ("jan", "january", "oca", "ocak"),
        ("feb", "february", "sub", "subat"),
        ("mar", "march", "mart"),
        ("apr", "april", "nis", "nisan"),
        ("may", "mayis"),
        ("jun", "june", "haz", "haziran"),
        ("jul", "july", "tem", "temmuz"),
        ("aug", "august", "agu", "agustos"),
        ("sep", "sept", "september", "eyl", "eylul"),
        ("oct", "october", "eki", "ekim"),
        ("nov", "november", "kas", "kasim"),
        ("dec", "december", "ara", "aralik"),
    ],
    start=1,
):
    for _name in _names:
        _MONTHS[_name] = _month

_PRESENT_WORDS = {
    _fold(word)
    for word in (
        "present",
        "current",
        "currently",
        "ongoing",
        "now",
        "today",
        "to date",
        "till date",
        "until now",
        "continuing",
        "devam ediyor",
        "devam etmekte",
        "devam",
        "halen",
        "hâlâ",
        "halen devam ediyor",
        "günümüz",
        "şu an",
        "şimdi",
    )
}

_SEPARATORS = r"[\s,.\-/]+"
_YEAR_ONLY = re.compile(r"^(\d{4})$")
_YEAR_MONTH = re.compile(r"^(\d{4})[-/.](\d{1,2})$")
_MONTH_YEAR = re.compile(r"^(\d{1,2})[-/.](\d{4})$")
_NAME_YEAR = re.compile(rf"^([^\W\d_]+){_SEPARATORS}(\d{{4}})$")
_YEAR_NAME = re.compile(rf"^(\d{{4}}){_SEPARATORS}([^\W\d_]+)\.?$")


def _format(year: int, month: int) -> str | None:
    if _MIN_YEAR <= year <= _MAX_YEAR and 1 <= month <= 12:
        return f"{year:04d}-{month:02d}"
    return None


def _is_present(text: str) -> bool:
    words_only = re.sub(r"[^\w\s]", "", _fold(text)).strip()
    return words_only in _PRESENT_WORDS


def _parse_known_format(text: str) -> str | None:
    if match := _YEAR_ONLY.match(text):
        year = int(match.group(1))
        return text if _MIN_YEAR <= year <= _MAX_YEAR else None
    if match := _YEAR_MONTH.match(text):
        return _format(int(match.group(1)), int(match.group(2)))
    if match := _MONTH_YEAR.match(text):
        return _format(int(match.group(2)), int(match.group(1)))
    if match := _NAME_YEAR.match(text):
        month = _MONTHS.get(_fold(match.group(1)))
        return _format(int(match.group(2)), month) if month else None
    if match := _YEAR_NAME.match(text):
        month = _MONTHS.get(_fold(match.group(2)))
        return _format(int(match.group(1)), month) if month else None
    return None


def normalize_date(value: object) -> object:
    """Normalize a date string; return anything that is not a string unchanged.

    * ``None`` stays ``None``; blank text becomes ``None``.
    * Recognized formats are converted to ``YYYY``, ``YYYY-MM`` or ``Present``.
    * Unrecognized text is returned stripped but otherwise exactly as written.
    * Non-string values (numbers, lists, ...) are passed through so that normal
      type validation reports them.
    """
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text:
        return None
    if _is_present(text):
        return PRESENT
    return _parse_known_format(text) or text
