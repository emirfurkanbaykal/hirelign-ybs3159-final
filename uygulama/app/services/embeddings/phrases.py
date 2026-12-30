"""Near matches by wording: a requirement phrase that contains the CV's skill.

A posting writes "CLTV modellerinde gelişim", the CV says "CLTV Modelleme". Embeddings can
rate such a pair low, and a model can answer differently on each run. This rule decides it by
the words, deterministically, and only with evidence in the CV:

* the CV skill's *distinctive* words (not "data", "analysis", "development", "model", ...)
  must all occur in the requirement phrase, with a Turkish or English ending allowed
  (``modelleme`` ~ ``modellerinde`` is not needed: only distinctive words are compared);
* they must cover more than half of the requirement's distinctive words, so a phrase that
  mostly asks for something else ("SQL Server administration" for "SQL") is not matched;
* what the CV skill does not cover must not be a skill of the dictionary by itself ("Java
  Spring" is not met by "Java"), and two different skills of the dictionary never match.

A one-letter name ("C", "R") has no distinctive word and is never matched this way.
Skill names are never logged.
"""

import re
from collections.abc import Sequence
from functools import lru_cache

from app.core.text import ascii_fold
from app.schemas.skill import Skill
from app.services.skills.dictionary import SkillDictionary
from app.services.skills.matching import without_apostrophe_ending

MIN_STEM_CHARS = 5  # a shorter word must be equal: "java" is not "javascript"
MAX_ENDING_CHARS = 8  # Turkish endings are long: "model" ~ "modellerinde"
_TOKEN = re.compile(r"[a-z0-9+#]+")

# Words that carry no skill by themselves, in Turkish and English (folded).
_FILLER = frozenset(
    [
        "ile",
        "ve",
        "veya",
        "ya",
        "da",
        "icin",
        "and",
        "or",
        "of",
        "the",
        "for",
        "in",
        "on",
        "with",
        "to",
        "a",
        "an",
        "as",
        "at",
        "by",
        "from",
        "uzerine",
        "konusunda",
        "alaninda",
        "alanindaki",
        "tarafindan",
        "olarak",
        "gibi",
    ]
)
_GENERIC = frozenset(
    [
        "veri",
        "data",
        "analiz",
        "analizi",
        "analysis",
        "analytics",
        "yonetim",
        "yonetimi",
        "management",
        "gelisim",
        "gelistirme",
        "gelistirici",
        "development",
        "developer",
        "model",
        "modeller",
        "modelleme",
        "modeling",
        "modelling",
        "tasarim",
        "design",
        "bilgi",
        "knowledge",
        "deneyim",
        "experience",
        "tecrube",
        "beceri",
        "skill",
        "skills",
        "yetenek",
        "sistem",
        "sistemler",
        "system",
        "systems",
        "uygulama",
        "uygulamalari",
        "application",
        "applications",
        "teknik",
        "teknikleri",
        "technique",
        "techniques",
        "yontem",
        "yontemleri",
        "method",
        "methods",
        "surec",
        "surecleri",
        "process",
        "processes",
        "proje",
        "projeler",
        "project",
        "projects",
        "calisma",
        "work",
        "uzman",
        "expert",
        "temel",
        "basic",
        "ileri",
        "advanced",
        "seviye",
        "level",
    ]
)


def _content_tokens(text: str) -> list[str]:
    tokens: list[str] = []
    for word in text.split():
        base = without_apostrophe_ending(word) or word
        tokens += [t for t in _TOKEN.findall(ascii_fold(base)) if t not in _FILLER]
    return [token for token in tokens if len(token) >= 2]


def _same_word(left: str, right: str) -> bool:
    if left == right:
        return True
    shorter, longer = sorted((left, right), key=len)
    return (
        len(shorter) >= MIN_STEM_CHARS
        and longer.startswith(shorter)
        and len(longer) - len(shorter) <= MAX_ENDING_CHARS
    )


@lru_cache(maxsize=20_000)
def _is_generic(word: str) -> bool:
    """A generic word, or the same word with an ending (``modellerinde`` ~ ``model``)."""
    return word in _GENERIC or any(_same_word(word, generic) for generic in _GENERIC)


class PhraseIndex:
    """The CV skills prepared once (their distinctive words), for many requirements."""

    def __init__(self, candidates: Sequence[Skill], dictionary: SkillDictionary) -> None:
        self._dictionary = dictionary
        self._by_word: dict[str, list[int]] = {}
        self._entries: list[tuple[Skill, list[str], str | None]] = []
        for candidate in candidates:
            mine = [w for w in _content_tokens(candidate.original) if not _is_generic(w)]
            if not mine:
                continue
            entry = dictionary.lookup(candidate.original)
            position = len(self._entries)
            self._entries.append((candidate, mine, entry.canonical if entry else None))
            for word in mine:
                self._by_word.setdefault(word[:MIN_STEM_CHARS], []).append(position)

    def contained(self, requirement: Skill) -> Skill | None:
        """The CV skill whose distinctive words the requirement phrase contains, or ``None``."""
        wanted = _content_tokens(requirement.original)
        wanted_distinct = [word for word in wanted if not _is_generic(word)]
        if not wanted_distinct:
            return None
        positions = sorted(
            {p for word in wanted for p in self._by_word.get(word[:MIN_STEM_CHARS], ())}
        )
        requirement_entry = self._dictionary.lookup(requirement.original)
        best: tuple[int, Skill] | None = None
        for position in positions:
            candidate, mine, canonical = self._entries[position]
            if not all(any(_same_word(w, other) for other in wanted) for w in mine):
                continue
            covered = [w for w in wanted_distinct if any(_same_word(w, own) for own in mine)]
            if len(covered) * 2 <= len(wanted_distinct):
                continue
            if any(
                self._dictionary.lookup(word) is not None
                for word in wanted_distinct
                if word not in covered
            ):
                continue
            if (
                canonical is not None
                and requirement_entry is not None
                and canonical != requirement_entry.canonical
            ):
                continue
            if best is None or len(covered) > best[0]:
                best = (len(covered), candidate)
        return best[1] if best else None


def contained_skill(
    requirement: Skill, candidates: Sequence[Skill], dictionary: SkillDictionary
) -> Skill | None:
    """One-off form of :meth:`PhraseIndex.contained`."""
    return PhraseIndex(candidates, dictionary).contained(requirement)
