"""Preservation check: tailoring may change wording, never what the CV states (S7-2).

The tailoring loop (S3-3) already rejects an answer that *adds* something the CV does not say.
This module guards the other direction: an answer that is clean, but quietly *loses* something
(the "30 %" of a bullet that was rephrased, the year a position started, a whole section).

``preservation_check(original, optimized)`` is a pure function. It returns what the optimized CV
lost, as a list of :class:`MissingItem`; an empty list means nothing was lost. What it looks for:

* **numbers**: every number written in the original text (percentages, counts, amounts, years in
  a sentence) is still written somewhere in the same entry (or, for the summary, in the summary).
  ``2,5`` and ``2.5`` are the same number; where a number sits inside a sentence does not matter,
  so a bullet may be reworded, merged with another or reordered;
* **dates**: every start, end and certification date of an entry is still the same date;
* **sections**: no entry of a list section (positions, education, projects, certifications,
  languages, leadership, references) is gone, and the summary, the skill lists and the contact
  details are still there;
* **skills**: a skill the original summary names is still named by the tailored summary.

``restore_missing`` is the answer to a failed check: **per item**, not all or nothing. The summary,
one position, one section: whatever failed goes back to its original text, and what passed keeps
its tailored wording. Nothing is dropped silently: the caller gets the number of items that fell
back (``fallback_items`` of the result).

What the check does not do: it does not decide whether new text is true (that is the job of the
hallucination validator and ``guards.check_output``), and it does not look at how a number is
used: ``12 minutes`` becoming ``12 hours`` keeps the 12.

Privacy: a ``MissingItem`` holds a number, a date, a skill or a section name taken from the CV.
It is data for the caller; it is **never logged** (callers log counts only). References are
third-party data: they are never sent to the model, so the check only ever sees them untouched.
"""

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel

from app.schemas.cv import CV
from app.schemas.optimization import OptimizedBullet, OptimizedCV
from app.services.hallucination.text import without_attested
from app.services.skills import SkillDictionary
from app.services.skills.evidence import surface_forms
from app.services.skills.matching import contains_term, numbers_in

MissingKind = Literal["number", "date", "section", "skill"]

# The list sections of a CV, in the order of the CV. Positions are checked like the others: the
# model rewrites their bullets only, and a lost number inside a bullet is reported per position.
LIST_SECTIONS = (
    "education",
    "work_experience",
    "projects",
    "certifications",
    "languages",
    "leadership_and_volunteering",
    "references",
)
DATE_FIELDS = ("start_date", "end_date", "date")


@dataclass(frozen=True, slots=True)
class MissingItem:
    """One thing the optimized CV lost.

    Attributes:
        kind: ``number``, ``date``, ``section`` or ``skill``.
        where: ``summary``, ``skills``, ``contact``, a list section (``references``) or one
            entry of it (``work_experience[1]``).
        value: The lost number, date or skill; for a lost section, how much of it was kept
            (``"1 of 2 kept"``). CV text: never log it.
    """

    kind: MissingKind
    where: str
    value: str


def _strings(value: Any) -> list[str]:
    """Every string inside a dumped model, in order."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in _strings(item)]
    if isinstance(value, list):
        return [text for item in value for text in _strings(item)]
    return []


def _entry_text(entry: BaseModel) -> str:
    """All text of an entry except its dates (the dates have a check of their own)."""
    data = entry.model_dump(mode="json", exclude=set(DATE_FIELDS))
    return " ".join(_strings(data))


def _same_date(first: str | None, second: str | None) -> bool:
    return (first or "").strip().casefold() == (second or "").strip().casefold()


def _kept(kept: int, total: int) -> str:
    return f"{kept} of {total} kept"


def _summary_items(original: CV, optimized: CV) -> list[MissingItem]:
    dictionary = SkillDictionary.bundled()  # "Power BI" keeps "PowerBI"
    if not original.summary:
        return []
    if not optimized.summary:
        return [MissingItem("section", "summary", _kept(0, 1))]
    items = [
        MissingItem("number", "summary", number)
        for number in sorted(numbers_in(original.summary) - numbers_in(optimized.summary))
    ]
    items += [
        MissingItem("skill", "summary", skill)
        for skill in original.skills.technical_skills
        if contains_term(original.summary, skill)
        and not any(contains_term(optimized.summary, f) for f in surface_forms(skill, dictionary))
    ]
    return items


def summary_must_keep(cv: CV) -> list[str]:
    """The skills and numbers of the CV's summary: a rewrite that loses one is taken back.

    The model is told, so that a good rewrite is not lost for one missing word.
    """
    if not cv.summary:
        return []
    skills = [
        s for s in without_attested(cv).skills.technical_skills if contains_term(cv.summary, s)
    ]
    return [*dict.fromkeys(skills), *sorted(numbers_in(cv.summary))]


def _skill_items(original: CV, optimized: CV) -> list[MissingItem]:
    wanted = [*original.skills.technical_skills, *original.skills.soft_skills]
    kept = {
        skill.casefold()
        for skill in (*optimized.skills.technical_skills, *optimized.skills.soft_skills)
    }
    lost = [skill for skill in wanted if skill.casefold() not in kept]
    if not lost:
        return []
    return [MissingItem("section", "skills", _kept(len(wanted) - len(lost), len(wanted)))]


def _contact_items(original: CV, optimized: CV) -> list[MissingItem]:
    before = original.contact.model_dump(mode="json", exclude_none=True)
    after = optimized.contact.model_dump(mode="json", exclude_none=True)
    kept = sum(1 for key, value in before.items() if after.get(key) == value)
    if kept == len(before):
        return []
    return [MissingItem("section", "contact", _kept(kept, len(before)))]


def _section_items(section: str, original: CV, optimized: CV) -> list[MissingItem]:
    before: list[BaseModel] = getattr(original, section)
    after: list[BaseModel] = getattr(optimized, section)
    items: list[MissingItem] = []
    if len(after) < len(before):
        items.append(MissingItem("section", section, _kept(len(after), len(before))))
    for index, (old, new) in enumerate(zip(before, after, strict=False)):
        where = f"{section}[{index}]"
        for field in DATE_FIELDS:
            date = getattr(old, field, None)
            if date and not _same_date(date, getattr(new, field, None)):
                items.append(MissingItem("date", where, date))
        lost = sorted(numbers_in(_entry_text(old)) - numbers_in(_entry_text(new)))
        items += [MissingItem("number", where, number) for number in lost]
    return items


def preservation_check(original_cv: CV, optimized_cv: CV) -> list[MissingItem]:
    """What ``optimized_cv`` lost of ``original_cv`` (empty if nothing). See the module docstring.

    Pure: neither CV is changed, and the same two CVs always give the same list.
    """
    items = [
        *_summary_items(original_cv, optimized_cv),
        *_skill_items(original_cv, optimized_cv),
        *_contact_items(original_cv, optimized_cv),
    ]
    for section in LIST_SECTIONS:
        items += _section_items(section, original_cv, optimized_cv)
    return items


def fallback_units(missing: list[MissingItem]) -> list[str]:
    """The items that must go back to the original: one per summary, section or entry.

    An entry of a section that is lost as a whole (``work_experience`` dropped a position) is not
    listed again: the section is restored, entries included.
    """
    whole = {item.where for item in missing if item.kind == "section"}
    units: dict[str, None] = {}
    for item in missing:
        if item.kind == "section" or item.where.split("[")[0] not in whole:
            units[item.where] = None
    return list(units)


def restore_missing(
    original_cv: CV, optimized_cv: CV, missing: list[MissingItem]
) -> tuple[CV, list[str]]:
    """Put the original text back wherever the check found something missing.

    Returns the CV and the restored items (see :func:`fallback_units`; their number is the count
    of items that fell back). What passed the check is left as it is. Neither argument is changed.
    A CV with nothing missing comes back as an equal copy and an empty list.
    """
    result = optimized_cv.model_copy(deep=True)
    units = fallback_units(missing)
    for unit in units:
        section, _, rest = unit.partition("[")
        if unit == "summary":
            result.summary = original_cv.summary
        elif unit == "skills":
            result.skills = original_cv.skills.model_copy(deep=True)
        elif unit == "contact":
            result.contact = original_cv.contact.model_copy(deep=True)
        elif rest:
            index = int(rest.rstrip("]"))
            getattr(result, section)[index] = getattr(original_cv, section)[index].model_copy(
                deep=True
            )
        else:
            entries: list[BaseModel] = getattr(original_cv, section)
            setattr(result, section, [entry.model_copy(deep=True) for entry in entries])
    return result, units


def reflect_fallback(answer: OptimizedCV, original_cv: CV, restored: list[str]) -> OptimizedCV:
    """The model's answer, with the restored items shown as they now are in the CV.

    The answer is kept next to the CV (``TailoringResult.optimized``), so it must not claim
    wording that was thrown away: a restored summary and the bullets of a restored position are
    the original ones again (each pointing to itself, no keywords). The answer holds nothing but
    the summary, the positions and the projects, so nothing else needs to be shown.
    """
    data = answer.model_copy(deep=True)
    for unit in restored:
        if unit == "summary":
            data.summary = original_cv.summary
        elif unit.startswith(("work_experience[", "projects[")):
            section, _, rest = unit.partition("[")
            index = int(rest.rstrip("]"))
            for entry in getattr(data, section):
                if entry.source_index == index:
                    entry.bullet_points = [
                        OptimizedBullet(text=text, source_bullets=[number])
                        for number, text in enumerate(
                            getattr(original_cv, section)[index].bullet_points
                        )
                    ]
    return data
