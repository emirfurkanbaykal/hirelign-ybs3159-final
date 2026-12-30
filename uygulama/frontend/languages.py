"""Spoken languages on the page: level choices and the CV's own way of writing a language.

The Languages section of a CV is written in the CV's own way: ``İngilizce (Orta-üstü (B2))``, or
``English (B2)``, or ``German - B2``. A language the person confirms is written the same way, so
that it looks like the rest of the section. The level is always the person's choice, never a
guess: this module only turns a level they picked into text.
"""

import re
from collections.abc import Sequence
from typing import Any, Final

LEVELS: Final = ("A1", "A2", "B1", "B2", "C1", "C2")
LEVEL_HINTS: Final = {
    "A1": "beginner",
    "A2": "elementary",
    "B1": "intermediate",
    "B2": "upper-intermediate",
    "C1": "advanced",
    "C2": "proficient or native",
}

# key -> (English name, Turkish name), and the names a CV or a posting may use for each.
_NAMES: Final = {
    "english": ("English", "İngilizce", ("english", "ingilizce")),
    "german": ("German", "Almanca", ("german", "almanca", "deutsch")),
    "french": ("French", "Fransızca", ("french", "fransizca", "francais")),
    "spanish": ("Spanish", "İspanyolca", ("spanish", "ispanyolca", "espanol")),
    "italian": ("Italian", "İtalyanca", ("italian", "italyanca", "italiano")),
    "russian": ("Russian", "Rusça", ("russian", "rusca")),
    "arabic": ("Arabic", "Arapça", ("arabic", "arapca")),
    "turkish": ("Turkish", "Türkçe", ("turkish", "turkce")),
    "japanese": ("Japanese", "Japonca", ("japanese", "japonca")),
    "chinese": ("Chinese", "Çince", ("chinese", "mandarin", "cince")),
    "korean": ("Korean", "Korece", ("korean", "korece")),
    "portuguese": ("Portuguese", "Portekizce", ("portuguese", "portekizce")),
    "dutch": ("Dutch", "Felemenkçe", ("dutch", "hollandaca", "felemenkce")),
    "persian": ("Persian", "Farsça", ("persian", "farsca", "farsi")),
    "polish": ("Polish", "Lehçe", ("polish", "lehce", "polonyaca")),
}
_TURKISH_WORDS: Final = {
    "A1": "Başlangıç",
    "A2": "Temel",
    "B1": "Orta",
    "B2": "Orta-üstü",
    "C1": "İleri",
    "C2": "Üst düzey",
}
_ENGLISH_WORDS: Final = {
    "A1": "Beginner",
    "A2": "Elementary",
    "B1": "Intermediate",
    "B2": "Upper-intermediate",
    "C1": "Advanced",
    "C2": "Proficient",
}
_TR = str.maketrans("çğıöşüâîû", "cgiosuaiu")
_CODE = re.compile(r"(?<![A-Za-z0-9])([ABCabc][12])(?![A-Za-z0-9])")
_WORD_AND_CODE = re.compile(r"^(?P<word>.*?)\s*\(\s*(?P<code>[ABC][12])\s*\)\s*$", re.IGNORECASE)


def _fold(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower().translate(_TR).strip()


def language_key(name: str) -> str | None:
    """The standard key of a language name (``Almanca`` -> ``german``), or ``None``."""
    folded = re.split(r"[(\-–,:/]", _fold(name))[0].strip()
    for key, (_english, _turkish, names) in _NAMES.items():
        if folded in names:
            return key
    return None


def level_in(text: str | None) -> str | None:
    """The CEFR code written in ``text`` (``Orta-üstü (B2)`` -> ``B2``), or ``None``."""
    found = _CODE.search(text or "")
    return found.group(1).upper() if found else None


def _entries(languages: Sequence[Any]) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    for item in languages:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            proficiency = item.get("proficiency")
            result.append((item["name"], proficiency if isinstance(proficiency, str) else ""))
    return result


def cv_is_turkish(languages: Sequence[Any]) -> bool:
    """Whether the CV's own language names are written in Turkish (``İngilizce``, ``Almanca``)."""
    for name, _proficiency in _entries(languages):
        key = language_key(name)
        if key is not None and _fold(name) in {_fold(_NAMES[key][1])} - {_fold(_NAMES[key][0])}:
            return True
    return False


def name_in_cv_style(posting_name: str, languages: Sequence[Any]) -> str:
    """The language name as the CV writes names: Turkish if the CV does, else the posting's own."""
    key = language_key(posting_name)
    if key is not None and cv_is_turkish(languages):
        return _NAMES[key][1]
    return posting_name.strip()


def level_text(level: str, languages: Sequence[Any]) -> str:
    """The level the person picked, written the way this CV writes its other levels.

    ``Orta-üstü (B2)`` when the CV writes a word and a code, ``B2`` when it writes bare codes, and
    a word and a code (in Turkish if the CV is Turkish) when it has no other level to copy.
    """
    if level not in LEVELS:
        raise ValueError("the level must be one of A1 to C2")
    entries = _entries(languages)
    styled = [(m, p) for _name, p in entries if (m := _WORD_AND_CODE.match(p.strip()))]
    if any(p.strip().upper() in LEVELS for _name, p in entries) and not styled:
        return level  # the CV writes its levels as bare codes
    for match, _proficiency in styled:
        if match.group("code").upper() == level and match.group("word").strip():
            return f"{match.group('word').strip()} ({level})"  # the CV's own word for it
    words = (
        _TURKISH_WORDS
        if (cv_is_turkish(languages) or _uses_turkish_words(styled))
        else _ENGLISH_WORDS
    )
    return f"{words[level]} ({level})"


def _uses_turkish_words(styled: Sequence[tuple[re.Match[str], str]]) -> bool:
    turkish = {_fold(word) for word in _TURKISH_WORDS.values()} | {"ana dil"}
    return any(_fold(match.group("word")) in turkish for match, _p in styled)


_TURKISH_STOPWORDS: Final = frozenset(
    {
        "ve",
        "ile",
        "için",
        "bir",
        "bu",
        "da",
        "de",
        "olan",
        "olarak",
        "veya",
        "gibi",
        "daha",
        "çok",
        "en",
        "ya",
        "ise",
        "ancak",
        "sahip",
        "bulunan",
        "tercihen",
        "yeni",
        "deneyim",
        "deneyimi",
        "çalışma",
        "çalışmak",
        "arayan",
        "aranan",
        "nitelikler",
        "yapmak",
        "hazırlamak",
        "takım",
        "ekip",
        "bilgi",
        "becerileri",
        "hakim",
        "ilgili",
        "üniversite",
        "okuyan",
        "mezun",
    }
)
_ENGLISH_STOPWORDS: Final = frozenset(
    {
        "the",
        "and",
        "with",
        "for",
        "of",
        "to",
        "in",
        "a",
        "an",
        "is",
        "are",
        "you",
        "we",
        "our",
        "your",
        "will",
        "be",
        "as",
        "or",
        "on",
        "at",
        "by",
        "from",
        "that",
        "this",
        "have",
        "has",
        "experience",
        "skills",
        "work",
        "team",
        "ability",
        "strong",
        "knowledge",
        "looking",
        "required",
        "preferred",
        "responsibilities",
        "requirements",
        "about",
        "role",
        "join",
    }
)
_TURKISH_LETTERS: Final = frozenset("çğıöşüÇĞİÖŞÜ")
_WORDS: Final = re.compile(r"[^\W\d_]+", re.UNICODE)
MIN_WORDS_TO_DETECT: Final = 8


def detect_language(text: str) -> str | None:
    """``tr`` or ``en`` for the language a posting is written in, ``None`` if it cannot be told.

    Plain counting (no model, nothing sent anywhere): common Turkish and English words, and a
    little weight for the letters only Turkish uses. Too short a text, or a tie, is ``None``.
    """
    words = [word.lower() for word in _WORDS.findall(text or "")]
    if len(words) < MIN_WORDS_TO_DETECT:
        return None
    turkish = sum(word in _TURKISH_STOPWORDS for word in words)
    english = sum(word in _ENGLISH_STOPWORDS for word in words)
    turkish += sum(any(char in _TURKISH_LETTERS for char in word) for word in words) // 3
    if turkish == english:
        return None
    return "tr" if turkish > english else "en"
