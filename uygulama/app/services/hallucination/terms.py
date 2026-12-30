"""Finding tools and names in a sentence, without a model.

Two ways, and it matters which one is exact:

* **Known tools (exact).** The synonym dictionary knows the technologies (``Kubernetes``,
  ``k8s``, ``Node.js``...). Every word, pair or triple of words in a sentence that the
  dictionary names as a technology is a *mention*, whatever it is called (``K8s`` is
  ``kubernetes``). A few technology names are also ordinary English words (``Go``, ``Excel``,
  ``Spark``, ``Rest``); they only count when written like a name: capitalized, and not as the
  first word of a sentence, where every word is capitalized.
* **Unknown names (best effort).** A word that *looks like a name* (``FastAPI``, ``S3``,
  ``C++``, or a capitalized word in the middle of a sentence) and that the original CV never
  uses may be a tool, a method, a product or a place the model made up. The shape of a word is a
  hint, not proof: this check can miss a name written in plain lowercase, and it can flag an
  acronym that is only a short form of words the CV spells out. A flagged word is reported with
  its exact spelling, so it can be removed or whitelisted.

The *general* skills of the dictionary (``leadership``, ``communication``...) are deliberately
not looked for in sentences: "managed a team" becoming "team leadership" is an ordinary
rephrasing, not a new fact.
"""

import re
from dataclasses import dataclass

from app.services.skills import SkillDictionary
from app.services.skills.dictionary import DictionaryEntry
from app.services.skills.evidence import AMBIGUOUS_TOOLS
from app.services.skills.matching import MIN_FORM_CHARS, ascii_fold, skill_key

# Words that are capitalized wherever they stand and say nothing about tools.
_MONTHS = (
    "January February March April May June July August September October November December "
    "Jan Feb Mar Apr Jun Jul Aug Sep Sept Oct Nov Dec Present Current "
    "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık"
)
ALWAYS_FINE = frozenset(ascii_fold(word) for word in _MONTHS.split())

_TOKEN = re.compile(r"\w[\w+#./'’-]*")
_APOSTROPHE_ENDING = re.compile(r"['’].*$")
_SENTENCE_BREAK = frozenset(".!?:;(•—–-\n")


@dataclass(frozen=True, slots=True)
class Token:
    """A word of a sentence.

    Attributes:
        base: The word as written, without trailing punctuation or a Turkish ending
            (``Kubernetes'te`` gives ``Kubernetes``).
        starts_sentence: ``True`` for the first word of a sentence or clause.
    """

    base: str
    starts_sentence: bool


@dataclass(frozen=True, slots=True)
class Mention:
    """A known technology named in a sentence."""

    canonical: str
    written: str


def tokenize(text: str) -> list[Token]:
    """The words of ``text`` in order (``CI/CD`` gives ``CI`` and ``CD``)."""
    tokens: list[Token] = []
    for match in _TOKEN.finditer(text):
        raw = match.group(0).rstrip(".-/'’")
        base = _APOSTROPHE_ENDING.sub("", raw)
        if not base:
            continue
        before = text[: match.start()].rstrip(" \t")
        starts = not before or before[-1] in _SENTENCE_BREAK
        for number, part in enumerate(base.split("/")):
            if part:
                tokens.append(Token(part, starts and number == 0))
    return tokens


def vocabulary(texts: list[str]) -> set[str]:
    """The folded words of all ``texts`` (the original CV's own vocabulary)."""
    return {ascii_fold(token.base) for text in texts for token in tokenize(text)}


def spellings(word: str) -> set[str]:
    """``word`` and its simple singular/plural forms, folded."""
    folded = ascii_fold(word)
    forms = {folded, folded + "s"}
    if folded.endswith("es"):
        forms.add(folded[:-2])
    if folded.endswith("s"):
        forms.add(folded[:-1])
    return forms


def looks_like_a_name(token: Token) -> bool:
    """``True`` if the shape of ``token`` suggests a tool, product or proper name."""
    base = token.base
    letters = [char for char in base if char.isalpha()]
    if len(base) < MIN_FORM_CHARS or not letters:
        return False
    inner_capital = any(char.isupper() for char in base[1:])
    has_digit = any(char.isdigit() for char in base)
    has_symbol = any(char in "+#" for char in base)
    capitalized_inside_sentence = base[0].isupper() and not token.starts_sentence
    return inner_capital or has_digit or has_symbol or capitalized_inside_sentence


def known_windows(
    tokens: list[Token], dictionary: SkillDictionary
) -> list[tuple[int, int, DictionaryEntry, str]]:
    """Every run of one to three words that the dictionary names as a skill (any scope).

    Returns ``(first word, number of words, entry, as written)``. Everyday words that are also
    tools only count when written like a name (see the module docstring).
    """
    found: list[tuple[int, int, DictionaryEntry, str]] = []
    for size in (1, 2, 3):
        for start in range(len(tokens) - size + 1):
            window = tokens[start : start + size]
            if any(token.starts_sentence for token in window[1:]):
                continue
            written = " ".join(token.base for token in window)
            if len(skill_key(written)) < MIN_FORM_CHARS:
                continue
            entry = dictionary.lookup(written)
            if entry is None:
                continue
            if size == 1 and skill_key(written) in AMBIGUOUS_TOOLS:
                first = window[0]
                if not first.base[0].isupper() or first.starts_sentence:
                    continue
            found.append((start, size, entry, written))
    return found


def tool_mentions(tokens: list[Token], dictionary: SkillDictionary) -> list[Mention]:
    """The known technologies named in ``tokens`` (see the module docstring)."""
    return [
        Mention(entry.canonical, written)
        for _, _, entry, written in known_windows(tokens, dictionary)
        if entry.scope == "technology"
    ]


def covered_tokens(tokens: list[Token], dictionary: SkillDictionary) -> set[int]:
    """The positions of the words that are part of a skill the dictionary knows.

    ``Machine Learning`` is one known skill: its two words are not "unknown names", even in a CV
    that writes it as ``Makine Öğrenmesi``.
    """
    return {
        index
        for start, size, _, _ in known_windows(tokens, dictionary)
        for index in range(start, start + size)
    }
