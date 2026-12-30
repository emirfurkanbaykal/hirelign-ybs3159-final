"""A skill the CV shows in its work or projects, although the skill list does not name it.

The matching compares a requirement with the skill lists only. A person who wrote "Süreç akışlarını
ve kabul kriterlerini hazırladım" under a job was told "no evidence" for both. Here the sentences of
the positions and projects are read as well, by words and in code: the requirement must be written
there. The summary is left out on purpose: it says what a person wants as often as what they did.

A skill of the dictionary ("pytest") is left to the tailoring step: it moves such a skill from the
sentences to the skill list, and the gain it reports is measured from a score without it. The report
only says that the CV writes about it (:func:`written_but_not_listed`). An abbreviation the
dictionary does not know ("BPMN") counts when a sentence has it in capitals.
"""

import re
from collections.abc import Sequence

from app.schemas.cv import CV
from app.schemas.matching import RequirementMatch
from app.services.job_posting.grounding import TextIndex, is_stated
from app.services.skills.dictionary import SkillDictionary
from app.services.skills.evidence import count_mentions, surface_forms

_WORD = re.compile(r"\w+")
_ABBREVIATION = re.compile(r"[A-Z][A-Z0-9]{2,7}")


def practice_lines(cv: CV) -> list[str]:
    """The sentences of the CV that tell what the person did."""
    lines: list[str] = []
    for job in cv.work_experience:
        lines += job.bullet_points
    for project in cv.projects:
        lines += [*([project.description] if project.description else []), *project.bullet_points]
    return lines


def is_practised(name: str, lines: Sequence[str], dictionary: SkillDictionary) -> bool:
    """Whether one of the sentences names the skill (all its words)."""
    if dictionary.lookup(name) is not None:
        return False  # the tailored CV surfaces it (see the module docstring)
    if _ABBREVIATION.fullmatch(name):
        written = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)")
        return any(written.search(line) for line in lines)
    if dictionary.technologies_named(name) or len(_WORD.findall(name)) < 2:
        return False  # one everyday word proves nothing; a tool in a phrase is the judge's work
    return any(is_stated(name, TextIndex(line)) for line in lines)


def written_but_not_listed(name: str, lines: Sequence[str], dictionary: SkillDictionary) -> bool:
    """Whether a sentence names a skill of the dictionary, under any of its names. It earns no
    points until the person puts it in the skill list, but "no evidence" would be untrue."""
    if dictionary.lookup(name) is None:
        return False
    forms = surface_forms(name, dictionary)
    return any(count_mentions(line, forms) > 0 for line in lines)


def met_in_practice(
    matches: Sequence[RequirementMatch], cv: CV, dictionary: SkillDictionary
) -> list[RequirementMatch]:
    """The matches, with an open requirement met when the CV names it in its own sentences."""
    lines = practice_lines(cv)
    return [
        RequirementMatch(
            requirement=match.requirement,
            candidate=match.requirement,
            similarity=1.0,
            status="matched",
            method="phrase",
        )
        if match.status == "missing" and is_practised(match.requirement.original, lines, dictionary)
        else match
        for match in matches
    ]
