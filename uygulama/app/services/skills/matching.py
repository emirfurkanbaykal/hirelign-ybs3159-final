"""How two skill names are compared: the lookup key, and the safety check for model matches.

The *key* of a skill ignores what never makes a skill different: case, spaces, hyphens, dots,
slashes, apostrophes, Turkish letters and accents. ``Java Script``, ``JavaScript`` and
``java-script`` share a key; ``Kubernetes`` and ``K8s`` do not (that is what the synonym list
is for). ``+`` and ``#`` are kept, because they are part of the name: ``C``, ``C++`` and ``C#``
have three different keys.
"""

import re

from app.core.text import ascii_fold as ascii_fold  # re-exported: many modules import it here

_NOT_PART_OF_THE_KEY = re.compile(r"[^a-z0-9+#]")
_TOKEN = re.compile(r"[a-z0-9+#]+")
# Turkish endings follow an apostrophe: Excel'de, Python'da, SQL'e.
_APOSTROPHE_ENDING = re.compile(r"^(?P<base>.+?)['’`´](?P<ending>[^\W\d_]{1,8})$")


def skill_key(text: str) -> str:
    """The comparison key of a skill name (empty if it has no Latin letters or digits)."""
    return _NOT_PART_OF_THE_KEY.sub("", ascii_fold(text).replace("&", "and"))


def without_apostrophe_ending(text: str) -> str | None:
    """``Excel'de`` -> ``Excel``; ``None`` if the text has no such ending."""
    match = _APOSTROPHE_ENDING.match(text.strip())
    return match.group("base") if match else None


def _tokens(text: str) -> set[str]:
    return set(_TOKEN.findall(ascii_fold(text)))


def is_safe_match(skill: str, standard: str) -> bool:
    """Whether a language model's claim "``skill`` is the same skill as ``standard``" is
    believable enough to accept.

    It rejects what looks like a merge of two similar names or a generalization, however
    confident the model is:

    * one key is the start of the other: ``java`` / ``javascript``, ``c`` / ``c++``,
      ``sql`` / ``sqlserver``;
    * the words of one are all among the words of the other: ``machine learning algorithms``
      is a more specific skill than ``machine learning``.

    Translations (``yapay zeka`` / ``artificial intelligence``) share neither, so they pass.
    """
    skill_key_, standard_key = skill_key(skill), skill_key(standard)
    if not skill_key_ or not standard_key:
        return False
    if skill_key_ == standard_key:
        return True
    if skill_key_.startswith(standard_key) or standard_key.startswith(skill_key_):
        return False
    skill_words, standard_words = _tokens(skill), _tokens(standard)
    return not (skill_words < standard_words or standard_words < skill_words)


MIN_FORM_CHARS = 2  # a one-letter name ("C", "R") cannot be told from an ordinary letter
_NUMBER = re.compile(r"(?<!\w)\d+(?:[.,]\d+)*")


def contains_term(text: str, term: str) -> bool:
    """``True`` if ``term`` occurs in ``text`` as a whole word or name.

    Case, accents and Turkish letters are ignored. A term only counts when it is not part of a
    longer name: ``java`` is not found in ``javascript``, ``c`` not in ``c++``. A Turkish ending
    after an apostrophe does not matter (``Kubernetes'te`` contains ``Kubernetes``).
    """
    folded = ascii_fold(term).strip()
    if len(folded) < MIN_FORM_CHARS:
        return False
    pattern = r"(?<![a-z0-9+#])" + re.escape(folded) + r"(?![a-z0-9+#])"
    return re.search(pattern, ascii_fold(text)) is not None


def numbers_in(text: str) -> set[str]:
    """The numbers written in ``text`` (digits, with ``,`` and ``.`` inside; ``2,5`` is ``2.5``)."""
    return {token.replace(",", ".") for token in _NUMBER.findall(text)}
