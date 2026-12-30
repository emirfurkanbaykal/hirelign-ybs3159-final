"""Checks that what the model extracted really occurs in the posting (anti-hallucination).

The prompt forbids inventing requirements, but a prompt is a request, not a guarantee: a model
can still write "React" for a "Frontend Developer" posting or "5 years" for "senior". This
module is the guarantee. It runs on the model's answer and removes everything that cannot be
found in the text the user pasted:

* a skill (or the job title) must occur in the text: as a phrase, or with each of its words
  (a word matches the same word with a short ending: ``API`` ~ ``APIs``, ``design`` ~
  ``designing``, ``Postgres`` ~ ``PostgreSQL``; but never ``Java`` ~ ``JavaScript``);
* a spoken language must be named in the text (in any of its Turkish or English names), and
  its level must be written there as a CEFR code or a level word;
* a number of years must be written next to a word for years (``3+ years``, ``en az 3 yıl``,
  ``three years``).

Limits, stated plainly: this proves a requirement is *in the text*, not that it is meant as a
requirement. A technology in the company history passes this check; the prompt and the live
evaluation are what keep it out of the lists. Everything here is deterministic: no LLM, no
network, no files.
"""

import re
from dataclasses import dataclass

from app.core.text import fold
from app.schemas.job_posting import JobPosting, LanguageRequirement
from app.services.job_posting.requirement_types import split_requirement_types
from app.services.languages import language_names, levels_in

MAX_ENDING_CHARS = 3  # "design" ~ "designing", "yönetim" ~ "yönetimi"
SHORT_WORD_CHARS = 3  # a three-letter word ("api", "sql") may only gain one letter
YEAR_WORD_WINDOW = 3  # a number counts as years if a year word is within this many words

_WORD = re.compile(r"\w+")
_YEAR_WORD_STARTS = ("year", "yr", "yil", "sene")  # "yıl" is folded to "yil"
_NUMBER_WORDS: dict[int, tuple[str, ...]] = {  # in folded form
    1: ("one", "bir"),
    2: ("two", "iki"),
    3: ("three", "üç"),
    4: ("four", "dört"),
    5: ("five", "beş"),
    6: ("six", "alti"),
    7: ("seven", "yedi"),
    8: ("eight", "sekiz"),
    9: ("nine", "dokuz"),
    10: ("ten", "on"),
}


def _same_word(left: str, right: str) -> bool:
    """Equal, or one is the other plus a short ending (never a different longer word)."""
    shorter, longer = (left, right) if len(left) <= len(right) else (right, left)
    if shorter == longer:
        return True
    if len(shorter) < SHORT_WORD_CHARS or not longer.startswith(shorter):
        return False
    allowed = 1 if len(shorter) == SHORT_WORD_CHARS else MAX_ENDING_CHARS
    return len(longer) - len(shorter) <= allowed


class TextIndex:
    """The posting text prepared once for many lookups."""

    def __init__(self, text: str) -> None:
        self._folded = fold(text)
        self.words: list[str] = _WORD.findall(self._folded)
        self._vocabulary = frozenset(self.words)

    def has_phrase(self, phrase: str) -> bool:
        """Whether the folded ``phrase`` occurs as whole words."""
        return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", self._folded) is not None

    def has_word(self, word: str) -> bool:
        """Whether ``word`` (folded) occurs, allowing a short ending."""
        return word in self._vocabulary or any(
            _same_word(word, other) for other in self._vocabulary
        )


def is_stated(item: str, index: TextIndex) -> bool:
    """Whether a skill or title can be found in the text (see the module docstring)."""
    phrase = fold(item)
    if not phrase:
        return False
    if index.has_phrase(phrase):
        return True
    words = _WORD.findall(phrase)
    return bool(words) and all(index.has_word(word) for word in words)


def years_are_stated(years: int, index: TextIndex) -> bool:
    """Whether the text names ``years`` as a number of years.

    ``0`` ("no experience needed") has no number to look for and is accepted: it means the
    same as ``None`` for matching.
    """
    if years == 0:
        return True
    forms = {str(years), *_NUMBER_WORDS.get(years, ())}
    words = index.words
    for position, word in enumerate(words):
        if word in forms:
            nearby = words[max(0, position - YEAR_WORD_WINDOW) : position + YEAR_WORD_WINDOW + 1]
            if any(other.startswith(_YEAR_WORD_STARTS) for other in nearby):
                return True
    return False


@dataclass(frozen=True, slots=True)
class GroundingResult:
    """The posting without what the text does not support.

    Attributes:
        posting: The checked posting (a new object; the input is not modified).
        removed: How many items were removed: skills, plus one each for a title or a number
            of years that the text does not support.
    """

    posting: JobPosting
    removed: int


def ground_posting(posting: JobPosting, text: str) -> GroundingResult:
    """Remove every skill, title and number of years that ``text`` does not support."""
    index = TextIndex(text)
    removed = 0

    def supported(skills: list[str]) -> list[str]:
        nonlocal removed
        kept = [skill for skill in skills if is_stated(skill, index)]
        removed += len(skills) - len(kept)
        return kept

    title = posting.job_title
    if title is not None and not is_stated(title, index):
        title = None
        removed += 1
    years = posting.minimum_years_of_experience
    if years is not None and not years_are_stated(years, index):
        years = None
        removed += 1

    stated_levels = levels_in(text)
    languages: list[LanguageRequirement] = []
    for language in posting.language_requirements:
        names = language_names(language.name) or (language.name,)
        if not any(is_stated(name, index) for name in names):
            removed += 1
            continue
        if language.level is not None and language.level not in stated_levels:
            removed += 1  # a level the text never writes is invented: the language stays
            language = LanguageRequirement(
                name=language.name, level=None, required=language.required
            )
        languages.append(language)

    study = posting.field_of_study
    if study is not None:
        fields = supported(study.fields)
        study = study.model_copy(update={"fields": fields}) if fields else None
    grounded = JobPosting(
        job_title=title,
        mandatory_skills=supported(posting.mandatory_skills),
        preferred_skills=supported(posting.preferred_skills),
        soft_skills=supported(posting.soft_skills),
        language_requirements=languages,
        other_requirements=supported(posting.other_requirements),
        minimum_years_of_experience=years,
        # The options of a group are skills: the validator keeps those the lists still hold.
        skill_alternatives=posting.skill_alternatives,
        field_of_study=study,
    )
    return GroundingResult(split_requirement_types(grounded), removed)
