"""Examples of one requirement are one requirement, not several.

"Süreç akışları, kullanıcı hikayeleri ve kabul kriterleri gibi dokümantasyon" asks for one thing
(documentation) and names examples of it. Read as four mandatory requirements, one sentence of the
posting took four shares and up to three penalties from the score. The same goes for a method with
its examples in brackets ("çevik metodolojiler (Scrum, Kanban)") that the model split in two.

Such items become one group of options (``skill_alternatives``), which the scoring already counts as
one requirement. Named technologies are left alone: "Python, SQL gibi dillere hakim" may well ask
for each of them, and joining them would raise a score without a reason.

A list that ends in "or similar" ("Power BI, Tableau, or similar tools", "vb.") says itself that any
of them will do, so there technologies are joined too, when the model did not.

Two names written as one ("Agile/Scrum") and two kinds of project in one phrase ("yazılım ve
iş akışı projelerinde") are one requirement as well.

Deterministic: it reads the sentence of the posting, no model and no network.
"""

import re
from typing import TYPE_CHECKING

from app.core.text import fold
from app.schemas.job_posting import JobPosting, SkillAlternatives
from app.services.job_posting.grounding import TextIndex, is_stated

if TYPE_CHECKING:
    from app.services.skills.dictionary import SkillDictionary

_CLAUSE = re.compile(r"[\n;•]|\.(?:\s|$)")
_BETWEEN = re.compile(r",|/|\s+(?:ve|veya|ya da|and|or)\s+")
_BRACKETS = re.compile(r"\s*\([^()]*\)")
_WORD = re.compile(r"\w+")
_MARKERS = (("gibi", False), ("such as", True))  # (word, the examples come after it)
_OR_SIMILAR = re.compile(
    r"(?:,|\s)\s*(?:(?:or|veya|ya da|ve)\s+)?(?:similar|equivalent|benzeri|benzer|vb)\b"
)
# The end of another requirement of the same sentence: "... analiz edebilecek, süreç akışları ..."
_ABILITY = re.compile(r"(?:[ae]bilecek|[ae]bilen|bilen|eden|yapan|sahip|hakim)$")


_PROJECTS = re.compile(r"\s+(?:proje(?:si|leri|ler)?|projects?)$")
_PROJECTS_IN_TEXT = re.compile(r"\s(?:proje(?:ler)|projects?\b)")


def group_examples(
    posting: JobPosting, text: str, dictionary: "SkillDictionary | None" = None
) -> JobPosting:
    """The posting with the examples of one requirement joined in one group of options."""
    from app.services.skills.dictionary import SkillDictionary  # the packages import each other

    known = dictionary if dictionary is not None else SkillDictionary.bundled()
    posting = _whole_lists(posting, text, known)
    grouped = {fold(option) for group in posting.skill_alternatives for option in group.options}
    added: list[SkillAlternatives] = []
    for items in (posting.mandatory_skills, posting.preferred_skills):
        free = [
            item
            for item in items
            if fold(item) not in grouped and not known.technologies_named(item)
        ]
        for options, open_ended in (
            *_same_base(items, grouped),
            *_slashed(free, text),
            *_kinds_of_project(free, text),
            *_named_examples(free, text),
        ):
            if len(options) < 2 or any(fold(option) in grouped for option in options):
                continue
            grouped.update(fold(option) for option in options)
            added.append(SkillAlternatives(options=options, open_ended=open_ended))
    # One list of the posting, even when the model put one tool among the pluses.
    for options, open_ended in _or_similar(
        [*posting.mandatory_skills, *posting.preferred_skills], text
    ):
        if len(options) > 1 and not any(fold(option) in grouped for option in options):
            grouped.update(fold(option) for option in options)
            added.append(SkillAlternatives(options=options, open_ended=open_ended))
    if not added:
        return posting
    return posting.model_copy(update={"skill_alternatives": [*posting.skill_alternatives, *added]})


def _whole_lists(posting: JobPosting, text: str, known: "SkillDictionary") -> JobPosting:
    """The posting with the technologies the model left out of an "A, B, or similar" list.

    With only "Tableau" read, a person who knows Power BI lost points for a list that names it.
    """
    lists = {
        "mandatory_skills": posting.mandatory_skills,
        "preferred_skills": posting.preferred_skills,
    }
    for clause in _CLAUSE.split(text):
        hit = _OR_SIMILAR.search(fold(clause))
        if hit is None:
            continue
        named = known.technologies_named(fold(clause)[: hit.start()])
        for key, items in lists.items():
            have = {name for item in items for name in known.technologies_named(item)}
            read = {n for each in lists.values() for i in each for n in known.technologies_named(i)}
            if not named & have:
                continue
            for name in sorted(named - read):
                place = re.search(rf"(?<!\w){re.escape(name)}(?!\w)", clause, re.IGNORECASE)
                if place is not None:
                    lists[key] = [*lists[key], place.group(0)]
            break
    return posting.model_copy(update=lists)


def _same_base(items: list[str], grouped: set[str]) -> list[tuple[list[str], bool]]:
    """ "X (A)" and "X (B)": one X, split by its examples."""
    by_base: dict[str, list[str]] = {}
    for item in items:
        base = _BRACKETS.sub("", item).strip()
        if base and base != item and fold(item) not in grouped:
            by_base.setdefault(fold(base), []).append(item)
    return [(options, False) for options in by_base.values()]


def _slashed(items: list[str], text: str) -> list[tuple[list[str], bool]]:
    """ "Agile/Scrum": two names of one way of working, written as one."""
    plain = fold(text)
    found: list[tuple[list[str], bool]] = []
    used: set[str] = set()
    for left in items:
        for right in items:
            pair = rf"(?<![\w/]){re.escape(fold(left))}\s*/\s*{re.escape(fold(right))}(?![\w/])"
            if left != right and not {left, right} & used and re.search(pair, plain):
                used |= {left, right}
                found.append(([left, right], False))
    return found


def _kinds_of_project(items: list[str], text: str) -> list[tuple[list[str], bool]]:
    """ "Yazılım ve iş akışı projelerinde rol alan": one experience, though two kinds are named."""
    kinds = {item: _PROJECTS.sub("", fold(item)) for item in items if _PROJECTS.search(fold(item))}
    found: list[tuple[list[str], bool]] = []
    for clause in _CLAUSE.split(_BRACKETS.sub("", fold(text))):
        head = _PROJECTS_IN_TEXT.search(clause)
        if head is None:
            continue
        pieces = {piece.strip() for piece in _BETWEEN.split(clause[: head.start()])}
        options = [item for item, kind in kinds.items() if kind in pieces]
        if len(options) > 1:
            found.append((options, False))
    return found


def _or_similar(items: list[str], text: str) -> list[tuple[list[str], bool]]:
    """The list before "or similar": its first piece may start with other words ("Familiarity
    with Power BI")."""
    found: list[tuple[list[str], bool]] = []
    for clause in _CLAUSE.split(fold(text)):
        hit = _OR_SIMILAR.search(clause)
        if hit is None:
            continue
        options: list[str] = []
        pieces = [piece.strip() for piece in _BETWEEN.split(clause[: hit.start()])]
        for piece in reversed([piece for piece in pieces if piece]):
            item = next((i for i in items if i not in options and _at_edge(i, piece, end=True)), "")
            if not item:
                break
            options.append(item)
            if len(_WORD.findall(piece)) > len(_WORD.findall(item)):
                break  # the sentence starts here
        found.append((options[::-1], True))
    return found


def _named_examples(items: list[str], text: str) -> list[tuple[list[str], bool]]:
    found: list[tuple[list[str], bool]] = []
    for clause in _CLAUSE.split(fold(text)):
        for marker, after in _MARKERS:
            left, hit, right = clause.partition(f" {marker} ")
            if not hit:
                continue
            listed, head = (right, left) if after else (left, right)
            options = _listed(listed, items, forward=after)
            if not options:
                continue
            named = next(
                (i for i in items if i not in options and _at_edge(i, head, end=after)), None
            )
            found.append(([*options, named] if named else options, True))
    return found


def _listed(part: str, items: list[str], *, forward: bool) -> list[str]:
    """The items of the unbroken list that touches the marker, in the order of the text."""
    pieces = [piece.strip() for piece in _BETWEEN.split(part) if piece.strip()]
    options: list[str] = []
    for piece in pieces if forward else reversed(pieces):
        words = _WORD.findall(piece)
        item = next((i for i in items if i not in options and _is_piece(i, piece, words)), None)
        if item is None or _ABILITY.search(words[-1]):
            break
        options.append(item)
    return options if forward else options[::-1]


def _is_piece(item: str, piece: str, words: list[str]) -> bool:
    return len(words) <= len(_WORD.findall(item)) + 1 and is_stated(item, TextIndex(piece))


def _at_edge(item: str, part: str, *, end: bool) -> bool:
    """Whether ``part`` ends (or starts) with the item."""
    size = len(_WORD.findall(item))
    words = _WORD.findall(part)
    near = words[-size:] if end else words[:size]
    return bool(near) and is_stated(item, TextIndex(" ".join(near)))
