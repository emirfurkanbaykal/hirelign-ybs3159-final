"""What a CV says in its own words, and how often it names a skill.

Shared by the hallucination validator (is a fact in the CV?), the optimizer's checks and the
uplift step (is a requirement evidenced in the sentences? is a keyword repeated too often?), so
all of them read a CV the same way.
"""

import re
from collections.abc import Iterable, Iterator
from functools import lru_cache
from typing import Any

from app.schemas.cv import CV
from app.services.skills.dictionary import SkillDictionary
from app.services.skills.matching import MIN_FORM_CHARS, ascii_fold

# Technology names that are also everyday words: counted only when written like a name.
AMBIGUOUS_TOOLS = frozenset(
    {
        "go", "excel", "express", "rest", "spark", "swift", "dart", "spring", "react", "jest",
        "flask", "node", "bash", "rails", "airflow", "cypress", "angular", "ruby", "rust", "sap",
        "sass", "kube", "mongo",
    }
)  # fmt: skip


def strings_of(value: Any) -> Iterator[str]:
    """Every string inside ``value`` (nested dicts and lists included)."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings_of(item)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from strings_of(item)


def cv_text(cv: CV) -> str:
    """Everything the candidate wrote in the CV, except the contact details."""
    return "\n".join(strings_of(cv.model_dump(mode="json", exclude={"contact"})))


def surface_forms(term: str, dictionary: SkillDictionary) -> tuple[str, ...]:
    """Every way ``term`` is written: as given, its standard name and its known aliases."""
    forms = [term]
    entry = dictionary.lookup(term)
    if entry is not None:
        forms += [entry.canonical, *entry.aliases]
    seen: set[str] = set()
    unique: list[str] = []
    for form in forms:
        key = ascii_fold(form)
        if key not in seen:
            seen.add(key)
            unique.append(form)
    return tuple(unique)


@lru_cache(maxsize=8192)
def _folded_with_map(text: str) -> tuple[str, tuple[int, ...]]:
    """``text`` without case or accents, and for each of its characters the place it came from."""
    chars: list[str] = []
    origin: list[int] = []
    for position, char in enumerate(text):
        if char.isspace():  # ``fold`` trims whitespace, which would glue the words together
            chars.append(" ")
            origin.append(position)
            continue
        for folded in ascii_fold(char):
            chars.append(folded)
            origin.append(position)
    return "".join(chars), tuple(origin)


def count_mentions(text: str, forms: Iterable[str]) -> int:
    """How many times ``text`` names a skill, under any of its ``forms``.

    Whole names only (``java`` is not found in ``javascript``); case, accents and Turkish letters
    are ignored, a Turkish ending after an apostrophe does not matter. The words of the text are
    matched once, longest name first, so two forms never count the same words twice (``React`` and
    ``React.js`` in ``React.js`` is one mention). Names that are also everyday words (``Go``,
    ``Excel``, ``Rest``) count only when written like a name, with a capital letter.
    """
    names = {ascii_fold(form).strip() for form in forms}
    names = {name for name in names if len(name) >= MIN_FORM_CHARS}
    if not names:
        return 0
    alternatives = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    pattern = re.compile(r"(?<![a-z0-9+#])(?:" + alternatives + r")(?![a-z0-9+#])")
    folded, origin = _folded_with_map(text)
    total = 0
    for match in pattern.finditer(folded):
        if match.group(0) in AMBIGUOUS_TOOLS and not text[origin[match.start()]].isupper():
            continue
        total += 1
    return total
