"""Keep a search to the place the person asked for.

The web search only gets the place as a hint, so it may pad a thin answer with listings from other
cities (a search for Istanbul that returns Bursa). This module drops a listing whose place is
clearly **another Turkish province** than the one asked for. Everything it cannot tell stays: a
listing with no place, a remote one, a district alone ("Kadıköy"), a country.
"""

import re
import unicodedata

from app.core.jobs import JobHit

# The 81 provinces, as ``fold`` writes them (lower case, no accents, dotless i is i).
PROVINCES = frozenset(
    [
        "adana",
        "adiyaman",
        "afyonkarahisar",
        "agri",
        "aksaray",
        "amasya",
        "ankara",
        "antalya",
        "ardahan",
        "artvin",
        "aydin",
        "balikesir",
        "bartin",
        "batman",
        "bayburt",
        "bilecik",
        "bingol",
        "bitlis",
        "bolu",
        "burdur",
        "bursa",
        "canakkale",
        "cankiri",
        "corum",
        "denizli",
        "diyarbakir",
        "duzce",
        "edirne",
        "elazig",
        "erzincan",
        "erzurum",
        "eskisehir",
        "gaziantep",
        "giresun",
        "gumushane",
        "hakkari",
        "hatay",
        "igdir",
        "isparta",
        "istanbul",
        "izmir",
        "kahramanmaras",
        "karabuk",
        "karaman",
        "kars",
        "kastamonu",
        "kayseri",
        "kilis",
        "kirikkale",
        "kirklareli",
        "kirsehir",
        "kocaeli",
        "konya",
        "kutahya",
        "malatya",
        "manisa",
        "mardin",
        "mersin",
        "mugla",
        "mus",
        "nevsehir",
        "nigde",
        "ordu",
        "osmaniye",
        "rize",
        "sakarya",
        "samsun",
        "sanliurfa",
        "siirt",
        "sinop",
        "sirnak",
        "sivas",
        "tekirdag",
        "tokat",
        "trabzon",
        "tunceli",
        "usak",
        "van",
        "yalova",
        "yozgat",
        "zonguldak",
    ]
)
_WORDS = re.compile(r"[a-z0-9]+")
_REMOTE = ("remote", "uzaktan")


def fold(text: str) -> str:
    """Lower case without accents; the Turkish dotted and dotless i both become ``i``."""
    plain = text.replace("İ", "i").replace("ı", "i").casefold()
    decomposed = unicodedata.normalize("NFD", plain)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def provinces_in(text: str | None) -> set[str]:
    """The provinces a text names (whole words only)."""
    return set(PROVINCES.intersection(_WORDS.findall(fold(text or ""))))


def drop_other_places(hits: list[JobHit], location: str | None) -> list[JobHit]:
    """Without the listings that are in another province than ``location`` (when it names one)."""
    wanted = provinces_in(location)
    if not wanted:
        return hits  # a country, a district or nothing: no listing is judged
    kept: list[JobHit] = []
    for hit in hits:
        place = fold(hit.place or "")
        if hit.work_mode == "remote" or any(word in place for word in _REMOTE):
            kept.append(hit)
            continue
        named = provinces_in(hit.place)
        if named and not (named & wanted):
            continue  # clearly somewhere else
        kept.append(hit)
    return kept
