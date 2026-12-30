"""What the posting calls a plus, or only an interest, is a plus, whatever list it was put in.

"Basic programming knowledge is an asset" stands under "Qualifications", and the model read it as
something the candidate must have. A mandatory skill that is stated only in sentences that say it is
optional moves to the preferred ones. A sentence that also says "required" decides nothing.

"Strong interest in SAP, digital transformation, data analytics, and AI" asks for interest, not for
skill: those are preferred too (decision of the product owner). The model read a different part of
that list each time, and the score moved with it, so the items it left out are added. Only when it
read one of the list, or the list names a known technology: "interest in our mission" adds nothing.

Deterministic: it reads the sentences of the posting, no model and no network.
"""

import re

from app.core.text import ascii_fold, fold
from app.schemas.job_posting import JobPosting
from app.services.job_posting.grounding import TextIndex, is_stated
from app.services.job_posting.sections import split_sections

_OPTIONAL = re.compile(
    r"\b(?:is|are|would be|will be|considered|as) (?:an? )?(?:strong |big |definite )?"
    r"(?:asset|plus|advantage|bonus)\b|\bnice to have\b|\bis (?:preferred|desirable)\b"
    r"|\((?:preferably|preferred)\)"
    r"|\btercih sebebi|\btercih nedeni|\btercih edilir|\barti olur|\bartidir"
    r"|\bavantaj(?:dir| saglar)"
)
_SENTENCE = re.compile(r"\n|(?<=[.!?;])\s+")  # a posting may be one long paragraph
_REQUIRED = re.compile(r"\b(?:required|must|mandatory|zorunlu|sart)")

_INTEREST = re.compile(r"\b(?:interest(?:ed)? in|passion(?:ate)? (?:for|about))\s+", re.IGNORECASE)
_WE = re.compile(r"\b(?:we|we're|our team) (?:are |is )?$", re.IGNORECASE)  # "we are interested in"
# Where the interest ends and a skill is asked for: "interest in AI and experience with Python".
_SKILL_WORD = re.compile(
    r"(?:,|\band\b|\bwith\b)[^,]*?\b(?:experience|experienced|knowledge|proficien\w+|familiar\w*"
    r"|skills?|degree|ability|command)\b",
    re.IGNORECASE,
)
_INTEREST_TR = re.compile(r"\bilgi duy|\bilgisi olan|\bilgili ol|\bmerakli\b")  # folded
_ABILITY_TR = re.compile(r"\b(?:\w*bilen|sahip|hakim|deneyimli|tecrubeli|mezunu?)\b")  # folded
_LIST = re.compile(r"\s*(?:,|\s/\s|\band\b|\bor\b|&)\s*", re.IGNORECASE)
_MAX_ITEM_WORDS = 4


def _interest(sentence: str) -> tuple[str, str]:
    """(what the sentence only asks an interest in, the rest of it)."""
    found = _INTEREST.search(sentence)
    if found is not None and not _WE.search(sentence[: found.start()]):
        end = _SKILL_WORD.search(sentence, found.end())
        stop = end.start() if end else len(sentence)
        return sentence[found.end() : stop], f"{sentence[: found.start()]} {sentence[stop:]}"
    plain = ascii_fold(sentence)
    turkish = _INTEREST_TR.search(plain)
    if turkish is not None:
        ability = [m.end() for m in _ABILITY_TR.finditer(plain, 0, turkish.start())]
        start = ability[-1] if ability else 0
        return plain[start : turkish.start()], f"{plain[:start]} {plain[turkish.end() :]}"
    return "", sentence


def _asked(text: str) -> str:
    """The part of the posting that says what is asked: the duties do not."""
    sections = split_sections(text)
    return f"{sections.requirements}\n{sections.other}" if sections.has_requirements else text


def demote_optional(posting: JobPosting, text: str) -> JobPosting:
    """The posting with the skills of optional lines among the preferred ones."""
    optional: list[str] = []
    other: list[str] = []
    for sentence in _SENTENCE.split(_asked(text)):
        plain = ascii_fold(sentence)
        if _REQUIRED.search(plain):
            other.append(sentence)
        elif _OPTIONAL.search(plain):
            optional.append(sentence)
        else:
            interest, rest = _interest(sentence)
            optional.append(interest)
            other.append(rest)
    if not any(part.strip() for part in optional):
        return posting
    pluses, rest_index = TextIndex("\n".join(optional)), TextIndex("\n".join(other))
    moved = [
        skill
        for skill in posting.mandatory_skills
        if is_stated(skill, pluses) and not is_stated(skill, rest_index)
    ]
    if not moved:
        return posting
    return posting.model_copy(
        update={
            "mandatory_skills": [s for s in posting.mandatory_skills if s not in moved],
            "preferred_skills": [*posting.preferred_skills, *moved],
        }
    )


def add_interests(posting: JobPosting, text: str) -> JobPosting:
    """The posting with the items of an English "interest in ..." list the model left out."""
    from app.services.skills.dictionary import SkillDictionary  # the packages import each other

    dictionary = SkillDictionary.bundled()
    named = [*posting.mandatory_skills, *posting.preferred_skills]
    named += [option for group in posting.skill_alternatives for option in group.options]
    known = {fold(name) for name in (*named, *posting.soft_skills)}
    added: list[str] = []
    for sentence in _SENTENCE.split(_asked(text)):
        if _REQUIRED.search(ascii_fold(sentence)) or not _INTEREST.search(sentence):
            continue
        items = [part.strip(" .;:!") for part in _LIST.split(_interest(sentence)[0])]
        items = [item for item in items if item and len(item.split()) <= _MAX_ITEM_WORDS]
        if len(items) < 2:
            continue
        if not any(fold(item) in known or dictionary.technologies_named(item) for item in items):
            continue
        for item in items:
            index = TextIndex(item)
            # "SAP S/4HANA" already stands for "SAP", and "AI" for "AI tools".
            if fold(item) in known or any(
                is_stated(name, index) or is_stated(item, TextIndex(name)) for name in named
            ):
                continue
            known.add(fold(item))
            added.append(item)
    if not added:
        return posting
    return posting.model_copy(update={"preferred_skills": [*posting.preferred_skills, *added]})
