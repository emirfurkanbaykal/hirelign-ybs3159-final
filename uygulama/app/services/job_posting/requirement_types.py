"""The type of each requirement: a skill, a spoken language, or something else.

The model is asked to put spoken languages and non-skills (a degree, a portfolio, a
hackathon) in their own lists, but a prompt is a request. This module is the guarantee: it
moves what is in the wrong list to the right one, by rules that look at the item and never at
one particular posting.

* An item that is just a spoken language, with or without a level (``İngilizce``, ``B2
  Almanca``, ``Fluent English``) is a language requirement.
* An item that is a degree, a student status, a portfolio, a competition, a work permit or a
  number of years is an "other" requirement: shown to the person, never scored as a skill.

Only skills count in the skill score. Deterministic: no LLM, no network, no files.
"""

import re

from app.core.text import ascii_fold
from app.schemas.job_posting import JobPosting, LanguageRequirement
from app.services.languages import language_key, level_of

_WORD = re.compile(r"[a-z0-9]+")
_FILLER = frozenset(
    (
        "level",
        "seviye",
        "seviyesi",
        "seviyede",
        "duzey",
        "duzeyi",
        "duzeyde",
        "fluent",
        "advanced",
        "intermediate",
        "basic",
        "good",
        "very",
        "iyi",
        "ileri",
        "orta",
        "temel",
        "ustu",
        "alti",
        "upper",
        "pre",
        "native",
        "language",
        "dil",
        "dili",
        "bilgisi",
        "knowledge",
        "speaking",
        "written",
        "spoken",
        "proficiency",
        "proficient",
        "akici",
        "en",
        "az",
        "at",
        "least",
        "minimum",
        "min",
        "or",
        "ve",
        "and",
        "ile",
        "with",
        "in",
        "of",
        "the",
        "a",
        "ana",
        "anadil",
        "bilingual",
        "mother",
        "tongue",
        "elementary",
        "beginner",
        "baslangic",
    )
)
_OTHER_MARKERS = (
    "bachelor",
    "master's",
    "masters degree",
    "master degree",
    "phd",
    "doctorate",
    "degree",
    "lisans",
    "yuksek lisans",
    "doktora",
    "mezun",
    "ogrenci",
    "student",
    "universite",
    "university",
    "portfolio",
    "portfoy",
    "hackathon",
    "datathon",
    "yarisma",
    "competition",
    "work permit",
    "calisma izni",
    "driving licen",
    "ehliyet",
    "askerlik",
    "military service",
)
_YEARS = re.compile(r"\d+\s*\+?\s*(?:years?|yil|yillik|sene)")


def language_from_item(item: str, *, required: bool) -> LanguageRequirement | None:
    """The language requirement an item stands for (``B2 Almanca``), or ``None``."""
    words = _WORD.findall(ascii_fold(item))
    languages = [word for word in words if language_key(word) is not None]
    if len(languages) != 1:
        return None
    level = level_of(item)
    rest = [
        word
        for word in words
        if word != languages[0] and word not in _FILLER and not re.fullmatch(r"[abc][12]", word)
    ]
    if rest:
        return None
    key = language_key(languages[0])
    assert key is not None  # checked above
    name = next(w for w in re.findall(r"\w+", item) if language_key(w) == key)
    return LanguageRequirement(name=name, level=level, required=required)


def is_other_requirement(item: str) -> bool:
    """Whether ``item`` is a degree, status, portfolio, competition or years, not a skill."""
    plain = ascii_fold(item)
    return any(marker in plain for marker in _OTHER_MARKERS) or _YEARS.search(plain) is not None


# Personal qualities a model sometimes lists as a skill the candidate must have. A CV cannot prove
# them, so they are shown for the person to check and never cost points.
_QUALITIES = frozenset(
    {
        "analitik dusunme", "analitik dusunce", "analytical thinking", "problem cozme",
        "problem cozme becerisi", "problem solving", "iletisim", "iletisim becerileri",
        "iletisim becerisi", "communication", "communication skills", "takim calismasi",
        "ekip calismasi", "teamwork", "zaman yonetimi", "time management", "liderlik",
        "leadership", "sorumluluk bilinci", "ogrenmeye acik", "detay odakli",
        "analytical", "analitik", "team work", "curious", "proactive", "eager to learn",
        "sunum", "ikna", "presentation", "persuasion",
    }
)  # fmt: skip
# Words around a quality that do not change it: "strong problem-solving skills".
_AROUND_QUALITY = frozenset(
    {
        "skill", "skills", "ability", "abilities", "mindset", "strong", "good", "excellent",
        "guclu", "iyi", "yuksek", "beceri", "becerisi", "becerileri", "yetenegi", "yetkinligi",
        "kabiliyeti", "etkin", "etkili", "yazili", "sozlu", "effective", "written", "verbal",
        "oral",
    }
)  # fmt: skip


_AND = re.compile(r"\s(?:ve|and)\s")


def _is_quality(item: str, soft: frozenset[str]) -> bool:
    plain = " ".join(ascii_fold(item).split())
    core = " ".join(word for word in _WORD.findall(plain) if word not in _AROUND_QUALITY)
    if plain in _QUALITIES or core in _QUALITIES or plain in soft:
        return True
    parts = _AND.split(core)  # "sunum ve ikna becerisi" is two qualities, not a skill
    return len(parts) > 1 and all(part in _QUALITIES for part in parts)


def split_requirement_types(posting: JobPosting) -> JobPosting:
    """The posting with every spoken language and every non-skill in its own list."""
    languages = list(posting.language_requirements)
    others = list(posting.other_requirements)

    # Listed as a skill and as a quality: a quality, unless it is a named technology.
    from app.services.skills.dictionary import SkillDictionary  # the packages import each other

    dictionary = SkillDictionary.bundled()
    listed_soft = frozenset(
        " ".join(ascii_fold(item).split())
        for item in posting.soft_skills
        if not dictionary.technologies_named(item)
    )
    qualities: list[str] = []

    def without_qualities(items: list[str]) -> list[str]:
        qualities.extend(item for item in items if _is_quality(item, listed_soft))
        return [item for item in items if not _is_quality(item, listed_soft)]

    def skills_only(items: list[str], *, required: bool) -> list[str]:
        kept: list[str] = []
        for item in items:
            language = language_from_item(item, required=required)
            if language is not None:
                languages.append(language)
            elif is_other_requirement(item):
                others.append(item)
            else:
                kept.append(item)
        return kept

    mandatory = without_qualities(skills_only(posting.mandatory_skills, required=True))
    preferred = without_qualities(skills_only(posting.preferred_skills, required=False))
    soft = skills_only(posting.soft_skills, required=False)
    have = {ascii_fold(item) for item in soft}
    soft += [item for item in qualities if ascii_fold(item) not in have]
    if (mandatory, preferred, soft) == (
        posting.mandatory_skills,
        posting.preferred_skills,
        posting.soft_skills,
    ):
        return posting
    return JobPosting(
        job_title=posting.job_title,
        mandatory_skills=mandatory,
        preferred_skills=preferred,
        soft_skills=soft,
        language_requirements=languages,
        other_requirements=others,  # the schema keeps each once
        minimum_years_of_experience=posting.minimum_years_of_experience,
        skill_alternatives=posting.skill_alternatives,
        field_of_study=posting.field_of_study,
    )
