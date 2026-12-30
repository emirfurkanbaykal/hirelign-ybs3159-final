"""How a requirement written by the scoring service is worded, and its key without the language.

A group of options and a field of study are put in words in the language of the answer ("Python /
Java or similar"). It is the same question in both languages, so its answer is remembered once.
"""

from typing import Final

REQUIREMENT_WORDS: Final[dict[str, dict[str, str]]] = {
    "tr": {"similar": "veya benzeri", "field": "Bölüm", "related": "veya ilgili bir bölüm"},
    "en": {"similar": "or similar", "field": "Field of study", "related": "or a related field"},
}
OPTIONS_PREFIX: Final = "options:"
FIELD_PREFIX: Final = "field_of_study:"
_OPEN: Final = " …"  # stands for "or similar" and "or a related field"


def question_key(canonical: str) -> str:
    """The canonical form of a requirement without the words of either language."""
    if canonical.startswith(OPTIONS_PREFIX):
        ending = "similar"
    elif canonical.startswith(FIELD_PREFIX):
        ending = "related"
    else:
        return canonical
    for words in REQUIREMENT_WORDS.values():
        label = f"{FIELD_PREFIX}{words['field'].casefold()}: "
        if canonical.startswith(label):
            canonical = FIELD_PREFIX + canonical.removeprefix(label)
        end = " " + words[ending].casefold()
        if canonical.endswith(end):
            return canonical.removesuffix(end) + _OPEN
    return canonical
