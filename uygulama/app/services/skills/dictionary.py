"""The local synonym dictionary: the fast, free, predictable part of skill normalization.

``synonyms.json`` lists, for each standard skill (the *canonical* form), the other ways it is
written: abbreviations (``k8s``), spelling variants (``Java Script``) and translations
(``Yapay Zeka``). It is data, not code: extend it by adding entries.

Rules enforced when the file is loaded (a broken file fails at startup, not at match time):

* canonical forms are lowercase and trimmed;
* no name may belong to two skills. Names are compared by their key (see ``matching``), so the
  list cannot silently merge ``Java Script`` into ``Java`` or ``K8s`` into two skills.

Each entry has a *scope*. ``technology`` entries (programming languages, frameworks, databases,
tools, platforms) are matched by the dictionary only. ``general`` entries (methods, concepts,
business, soft and spoken-language skills) may also be matched by the language model for names
the list does not know. Technologies are kept away from the model on purpose: that is where
over-normalization hurts most (a library is not its language).
"""

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.services.skills.matching import ascii_fold, skill_key, without_apostrophe_ending

DICTIONARY_PATH = Path(__file__).with_name("synonyms.json")

Scope = Literal["technology", "general"]


MIN_NAMED_CHARS = 3  # "go" and "r" inside a sentence are words, not technologies


class SkillDictionaryError(ValueError):
    """The synonym dictionary is invalid (unreadable, malformed or ambiguous)."""


class DictionaryEntry(BaseModel):
    """One standard skill and the other names it is known by."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    canonical: str = Field(min_length=1)
    aliases: tuple[str, ...] = ()
    scope: Scope

    @field_validator("canonical")
    @classmethod
    def _canonical_is_lowercase_and_trimmed(cls, value: str) -> str:
        if value != value.strip() or value != value.casefold():
            raise ValueError(f"canonical {value!r} must be lowercase and trimmed")
        return value

    @field_validator("aliases")
    @classmethod
    def _aliases_are_trimmed_and_not_blank(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        for value in values:
            if not value.strip() or value != value.strip():
                raise ValueError(f"alias {value!r} must be non-blank and trimmed")
        return values


class _DictionaryFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1]
    skills: tuple[DictionaryEntry, ...]


class SkillDictionary:
    """Looks up skill names in the synonym list."""

    def __init__(self, entries: tuple[DictionaryEntry, ...]) -> None:
        """Build the index.

        Raises:
            SkillDictionaryError: A canonical form or a name occurs twice, or a name has no
                Latin letters or digits (it could never be looked up).
        """
        self._entries = entries
        self._index: dict[str, DictionaryEntry] = {}
        for entry in entries:
            for name in (entry.canonical, *entry.aliases):
                key = skill_key(name)
                if not key:
                    raise SkillDictionaryError(f"{name!r} (of {entry.canonical!r}) has no key")
                owner = self._index.setdefault(key, entry)
                if owner is not entry:
                    raise SkillDictionaryError(
                        f"{name!r} is ambiguous: it belongs to both "
                        f"{owner.canonical!r} and {entry.canonical!r}"
                    )
        self._technology_names = {
            name: entry.canonical
            for entry in entries
            if entry.scope == "technology"
            for name in (ascii_fold(item).strip() for item in (entry.canonical, *entry.aliases))
            if len(name) >= MIN_NAMED_CHARS or not name.isalnum()
        }
        longest_first = sorted(self._technology_names, key=len, reverse=True)
        self._technology_pattern = re.compile(
            r"(?<![a-z0-9+#])(?:"
            + ("|".join(map(re.escape, longest_first)) or r"(?!)")
            + r")(?![a-z0-9+#])"
        )

    @classmethod
    def from_json(cls, text: str) -> "SkillDictionary":
        """Parse the dictionary file content.

        Raises:
            SkillDictionaryError: Malformed or ambiguous content.
        """
        try:
            return cls(_DictionaryFile.model_validate_json(text).skills)
        except ValidationError as error:
            first = error.errors()[0]
            location = ".".join(str(part) for part in first["loc"])
            raise SkillDictionaryError(
                f"invalid dictionary at {location}: {first['msg']}"
            ) from None

    @classmethod
    def from_file(cls, path: Path = DICTIONARY_PATH) -> "SkillDictionary":
        """Load a dictionary file (the bundled one by default)."""
        return cls.from_json(path.read_text(encoding="utf-8"))

    @classmethod
    @lru_cache(maxsize=1)
    def bundled(cls) -> "SkillDictionary":
        """The bundled dictionary, loaded once (it never changes while the program runs)."""
        return cls.from_file()

    @property
    def entries(self) -> tuple[DictionaryEntry, ...]:
        return self._entries

    def __len__(self) -> int:
        return len(self._entries)

    def lookup(self, skill: str) -> DictionaryEntry | None:
        """The entry ``skill`` belongs to, or ``None`` if the list does not know the name.

        A Turkish apostrophe ending is ignored only when the name as written is unknown
        (``Excel'de`` finds ``excel``).
        """
        key = skill_key(skill)
        if key and key in self._index:
            return self._index[key]
        base = without_apostrophe_ending(skill)
        if base is not None:
            base_key = skill_key(base)
            if base_key:
                return self._index.get(base_key)
        return None

    def technologies_named(self, text: str) -> frozenset[str]:
        """The technologies of the list that ``text`` names as whole words, by standard name.

        "Power BI ile rapor hazırlama" names ``power bi``. The longest name wins ("SQL Server" is
        not also "SQL"). Names too short to be told from ordinary words are not looked for.
        """
        return frozenset(
            self._technology_names[match.group(0)]
            for match in self._technology_pattern.finditer(ascii_fold(text))
        )

    def general_entries(self) -> tuple[DictionaryEntry, ...]:
        """The entries a language model may match unknown names to."""
        return tuple(entry for entry in self._entries if entry.scope == "general")
