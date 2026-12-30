"""Spoken languages: their names in Turkish and English, their levels, and the level check.

A job posting that asks for "B2 German" is not asking for a skill: the CV answers it in its
Languages section ("Almanca (Orta-üstü (B2))"). This module is the deterministic part of that
comparison: it knows the names of the common languages in Turkish and English, reads a level
written as a CEFR code or as a word, and decides whether a CV language meets a requirement.

Nothing is guessed. A language the CV does not list is not met, and a level the CV does not
state cannot meet a requirement that names a level. The CV text is never logged.
"""

import re
from dataclasses import dataclass
from typing import Literal

from app.core.text import ascii_fold
from app.schemas.cv import Language
from app.schemas.job_posting import LanguageRequirement
from app.schemas.matching import RequirementMatch
from app.schemas.skill import LANGUAGE_CANONICAL_PREFIX, Skill

LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2")
MAX_ENDING_CHARS = 4  # "almancayı", "ingilizcesi"

# Each language once, under its names in folded form (see ``ascii_fold``).
_NAMES: dict[str, tuple[str, ...]] = {
    "english": ("english", "ingilizce"),
    "german": ("german", "almanca", "deutsch"),
    "french": ("french", "fransizca", "francais"),
    "spanish": ("spanish", "ispanyolca", "espanol"),
    "italian": ("italian", "italyanca", "italiano"),
    "russian": ("russian", "rusca"),
    "arabic": ("arabic", "arapca"),
    "turkish": ("turkish", "turkce"),
    "japanese": ("japanese", "japonca"),
    "chinese": ("chinese", "mandarin", "cince"),
    "korean": ("korean", "korece"),
    "portuguese": ("portuguese", "portekizce"),
    "dutch": ("dutch", "hollandaca", "felemenkce"),
    "persian": ("persian", "farsca", "farsi"),
    "polish": ("polish", "lehce", "polonyaca"),
    "greek": ("greek", "yunanca"),
    "azerbaijani": ("azerbaijani", "azerice"),
    "ukrainian": ("ukrainian", "ukraynaca"),
    "swedish": ("swedish", "isvecce"),
    "hindi": ("hindi",),
}
_LANGUAGE_BY_NAME = {name: key for key, names in _NAMES.items() for name in names}

# Words for a level, checked in this order (the longer phrase first).
_LEVEL_WORDS: tuple[tuple[str, str], ...] = (
    ("upper intermediate", "B2"),
    ("upper-intermediate", "B2"),
    ("orta ustu", "B2"),
    ("orta-ustu", "B2"),
    ("pre intermediate", "A2"),
    ("pre-intermediate", "A2"),
    ("orta alti", "A2"),
    ("intermediate", "B1"),
    ("orta", "B1"),
    ("mother tongue", "C2"),
    ("native", "C2"),
    ("ana dil", "C2"),
    ("anadil", "C2"),
    ("bilingual", "C2"),
    ("proficient", "C2"),
    ("fluent", "C1"),
    ("advanced", "C1"),
    ("akici", "C1"),
    ("ileri", "C1"),
    ("elementary", "A2"),
    ("beginner", "A1"),
    ("basic", "A2"),
    ("temel", "A2"),
    ("baslangic", "A1"),
)
_CEFR = re.compile(r"(?<![a-z0-9])([abc][12])(?![a-z0-9])")

LanguageStatus = Literal["met", "level_too_low", "level_unknown", "absent"]


def language_key(name: str) -> str | None:
    """The standard key of a language name (``Almanca`` -> ``german``), or ``None``.

    A short ending is allowed (``Almancayı``); a name the table does not know gives ``None``.
    """
    folded = re.split(r"[(\-–,:/]", ascii_fold(name))[0].strip()  # "English (C1)" -> "english"
    if folded in _LANGUAGE_BY_NAME:
        return _LANGUAGE_BY_NAME[folded]
    for known, key in _LANGUAGE_BY_NAME.items():
        if folded.startswith(known) and len(folded) - len(known) <= (MAX_ENDING_CHARS):
            return key
    return None


def language_names(name: str) -> tuple[str, ...]:
    """Every name of the language ``name`` stands for (empty if it is not a known language)."""
    key = language_key(name)
    return _NAMES[key] if key is not None else ()


def level_of(text: str | None) -> str | None:
    """The CEFR level written in ``text`` (a code or a word), or ``None`` if it has none."""
    if not text:
        return None
    folded = ascii_fold(text)
    code = _CEFR.search(folded)
    if code is not None:
        return code.group(1).upper()
    for word, level in _LEVEL_WORDS:
        if re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", folded):
            return level
    return None


def levels_in(text: str) -> set[str]:
    """Every CEFR level ``text`` writes anywhere, as a code or as a level word."""
    folded = ascii_fold(text)
    found = {match.upper() for match in _CEFR.findall(folded)}
    for word, level in _LEVEL_WORDS:
        if re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", folded):
            found.add(level)
    return found


def is_language_name(name: str) -> bool:
    """Whether ``name`` is the name of a spoken language this module knows."""
    return language_key(name) is not None


@dataclass(frozen=True, slots=True)
class LanguageCheck:
    """The answer for one language requirement.

    Attributes:
        status: ``met``, ``level_too_low`` (the CV level is below the required one),
            ``level_unknown`` (the CV lists the language but no readable level, and the posting
            names one) or ``absent`` (the CV does not list the language).
        language: The CV's entry for the language (``None`` when absent).
        cv_level: The CEFR level read from that entry (``None`` if unreadable).
    """

    status: LanguageStatus
    language: Language | None = None
    cv_level: str | None = None


def check_language(requirement: LanguageRequirement, cv_languages: list[Language]) -> LanguageCheck:
    """Whether the CV's Languages section meets ``requirement``.

    The language must be listed. Without a required level, listing it is enough. With one, the
    CV's level must be stated and at least as high; a missing level is not assumed.
    """
    wanted = language_key(requirement.name) or ascii_fold(requirement.name).strip()
    entry = next(
        (
            language
            for language in cv_languages
            if (language_key(language.name) or ascii_fold(language.name).strip()) == wanted
        ),
        None,
    )
    if entry is None:
        return LanguageCheck("absent")
    cv_level = level_of(entry.proficiency) or level_of(entry.name)
    if requirement.level is None:
        return LanguageCheck("met", entry, cv_level)
    if cv_level is None:
        return LanguageCheck("level_unknown", entry)
    if LEVELS.index(cv_level) < LEVELS.index(requirement.level):
        return LanguageCheck("level_too_low", entry, cv_level)
    return LanguageCheck("met", entry, cv_level)


def requirement_label(requirement: LanguageRequirement) -> str:
    """How a language requirement is shown: ``German (B2)`` or ``German``."""
    return f"{requirement.name} ({requirement.level})" if requirement.level else requirement.name


def _skill(original: str, canonical: str) -> Skill:
    return Skill(original=original, canonical=canonical.casefold(), resolution="dictionary")


def language_matches(
    requirements: list[LanguageRequirement], cv_languages: list[Language]
) -> list[RequirementMatch]:
    """One match per language requirement, in order, so none is dropped silently.

    A met requirement is an exact match with the CV's own entry. A requirement the CV does not
    meet is *missing* and names the closest thing the CV has (its entry for that language, with
    the level it states), so the person sees why.
    """
    matches: list[RequirementMatch] = []
    for requirement in requirements:
        key = language_key(requirement.name) or ascii_fold(requirement.name).strip()
        wanted = _skill(
            requirement_label(requirement),
            f"{LANGUAGE_CANONICAL_PREFIX}{key}:{requirement.level or 'any'}",
        )
        check = check_language(requirement, cv_languages)
        entry = check.language
        have = None
        if entry is not None:
            have = _skill(
                f"{entry.name} ({entry.proficiency})" if entry.proficiency else entry.name,
                f"{LANGUAGE_CANONICAL_PREFIX}{key}:{check.cv_level or 'unknown'}",
            )
        if check.status == "met" and have is not None:
            matches.append(
                RequirementMatch(
                    requirement=wanted,
                    candidate=have,
                    similarity=1.0,
                    status="matched",
                    method="exact",
                )
            )
        elif have is not None:
            matches.append(
                RequirementMatch(
                    requirement=wanted,
                    candidate=have,
                    similarity=0.0,
                    status="missing",
                    method="semantic",
                )
            )
        else:
            matches.append(
                RequirementMatch(
                    requirement=wanted, similarity=0.0, status="missing", method="none"
                )
            )
    return matches
