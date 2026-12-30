"""One rejected sentence goes back to the original, not the whole CV (S8-3).

When every attempt of the model is rejected, the old answer was "the original CV, untouched". That
throws away the sentences that were fine. This module finds *where* the checks found a problem
(the summary, one bullet point, one position) and puts the original text back for exactly those
places. The rest of the model's answer is kept, and the whole result goes through every check
again before it is returned.

A problem that cannot be tied to a sentence (a skill list, a contact detail, a position that is
missing, a changed company) is not repaired this way: the caller falls back to the original CV.

Only places (``summary``, ``work_experience[1].bullet_points[0]``) are handled here, never the
text of the CV. Nothing in this module logs.
"""

import re
from collections.abc import Iterable

from app.core.optimization import HallucinationError, HallucinationGuard, RuleViolationError
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.optimization import (
    OptimizedBullet,
    OptimizedCV,
    OptimizedExperience,
    OptimizedProject,
)
from app.schemas.scoring import ScoringResult
from app.services.optimization.guards import MAX_KEYWORD_MENTIONS, check_output
from app.services.optimization.merge import apply_optimization
from app.services.optimization.preservation import (
    preservation_check,
    reflect_fallback,
    restore_missing,
)
from app.services.skills import SkillDictionary

SUMMARY = "summary"
_PLACE = re.compile(
    r"^(?P<summary>summary)(?![\w\[])|"
    r"^(?P<section>work_experience|projects)\[(?P<position>\d+)\]"
    r"(?:\.bullet_points\[(?P<bullet>\d+)\])?(?![\w\[])"
)
_ENTRY = re.compile(r"(work_experience|projects)\[(\d+)\](?:\.bullet_points\[(\d+)\])?")
# A place is followed by ``.field`` (``.keywords_used``), ``:`` or the end: not by another section.


def _entries(answer: OptimizedCV, section: str) -> list[OptimizedExperience | OptimizedProject]:
    return [*(answer.projects if section == "projects" else answer.work_experience)]


def place_of(where: str) -> str | None:
    """The unit a problem belongs to: ``summary``, an entry or a bullet; else None.

    ``work_experience[1].bullet_points[0].keywords_used`` belongs to the bullet. A problem about a
    list that is not a sentence (``skills.soft_skills``, ``contact.email``) belongs to no unit.
    """
    found = _PLACE.match(where.strip())
    if found is None:
        return None
    if found.group("summary"):
        return SUMMARY
    entry = f"{found.group('section')}[{found.group('position')}]"
    bullet = found.group("bullet")
    return entry if bullet is None else f"{entry}.bullet_points[{bullet}]"


def places_of(wheres: Iterable[str]) -> list[str] | None:
    """The units of all the problems, each once; ``None`` if one of them belongs to no unit."""
    units: dict[str, None] = {}
    for where in wheres:
        unit = place_of(where)
        if unit is None:
            return None
        units[unit] = None
    return list(units)


def problem_place(problem: str) -> str:
    """The place at the start of a rule problem (``work_experience[0].bullet_points[1]: ...``)."""
    return problem.partition(":")[0]


def _original_bullets(
    cv: CV, section: str, index: int, sources: Iterable[int]
) -> list[OptimizedBullet]:
    bullets: list[str] = getattr(cv, section)[index].bullet_points
    return [
        OptimizedBullet(text=bullets[number], source_bullets=[number])
        for number in sources
        if 0 <= number < len(bullets)
    ]


def _order(unit: str) -> tuple[str, int, int, int]:
    found = _ENTRY.fullmatch(unit)
    if found is None:
        return ("", -1, 0, 0)
    bullet = found.group(3)
    return (
        found.group(1),
        int(found.group(2)),
        0 if bullet is None else 1,
        -int(bullet) if bullet else 0,
    )


def revert(answer: OptimizedCV, cv: CV, units: Iterable[str]) -> tuple[OptimizedCV, list[str]]:
    """The answer with the original text back at ``units``, and the units that were reverted.

    A reverted bullet is replaced, in its place, by the original bullet(s) it rephrased (one that
    another kept bullet also covers is not repeated). A reverted position gets all its original
    bullets. A unit that does not exist in the answer is ignored. ``answer`` is not changed.
    """
    data = answer.model_copy(deep=True)
    done: dict[str, None] = {}
    wanted = list(dict.fromkeys(units))
    positions = {
        unit for unit in wanted if re.fullmatch(r"(?:work_experience|projects)\[\d+\]", unit)
    }
    # A reverted position covers its bullets; bullets go from the last to the first so that a
    # replacement (one bullet may become two originals) never moves a bullet still to be reverted.
    wanted = [
        unit for unit in wanted if unit in positions or unit.partition(".")[0] not in positions
    ]
    wanted.sort(key=_order)
    for unit in wanted:
        if unit == SUMMARY:
            if data.summary != cv.summary:
                data.summary = cv.summary
            done[unit] = None
            continue
        found = _ENTRY.fullmatch(unit)
        if found is None:
            continue
        section, index = found.group(1), int(found.group(2))
        entry = next((e for e in _entries(data, section) if e.source_index == index), None)
        if entry is None or index >= len(getattr(cv, section)):
            continue
        count = len(getattr(cv, section)[index].bullet_points)
        if found.group(3) is None or int(found.group(3)) >= len(entry.bullet_points):
            if found.group(3) is None:
                entry.bullet_points = _original_bullets(cv, section, index, range(count))
                done[unit] = None
            continue
        number = int(found.group(3))
        others = {
            source
            for other, bullet in enumerate(entry.bullet_points)
            if other != number
            for source in bullet.source_bullets
        }
        own = [s for s in entry.bullet_points[number].source_bullets if s not in others]
        entry.bullet_points[number : number + 1] = _original_bullets(cv, section, index, own)
        done[unit] = None
    return data, list(done)


def sentence_count(answer: OptimizedCV, cv: CV) -> int:
    """How many sentences the answer rewrites: the summary (if the CV has one) and each bullet."""
    return (1 if cv.summary and answer.summary else 0) + sum(
        len(entry.bullet_points) for entry in answer.entries()
    )


def reverted_sentences(answer: OptimizedCV, units: Iterable[str]) -> int:
    """How many sentences of ``answer`` the units cover: a position covers all its bullets."""
    total = 0
    for unit in units:
        found = _ENTRY.fullmatch(unit)
        if unit == SUMMARY or (found is not None and found.group(3) is not None):
            total += 1
        elif found is not None:
            total += sum(
                len(entry.bullet_points)
                for entry in _entries(answer, found.group(1))
                if entry.source_index == int(found.group(2))
            )
    return total


async def salvage_answer(
    cv: CV,
    job: JobPosting,
    scoring: ScoringResult,
    answer: OptimizedCV,
    error: BaseException,
    also: tuple[str, ...],
    validator: HallucinationGuard,
    dictionary: SkillDictionary,
    *,
    rounds: int = 3,
    max_keyword_mentions: int = MAX_KEYWORD_MENTIONS,
) -> tuple[OptimizedCV, CV, list[str]] | None:
    """The last rejected answer with only its rejected places put back, or ``None``.

    ``None`` means the rejection cannot be tied to sentences, or what is left after putting them
    back is still rejected, or nothing of the rewrite is left: then the caller returns the
    original CV. The result has passed every check again, like any accepted answer. Returns the
    answer, the merged CV and the places that went back (also those of the preservation check).
    """
    reverted: dict[str, None] = {}
    current = answer
    for _ in range(rounds):
        wheres = _places_of_rejection(error, also)
        units = places_of(wheres) if wheres else None
        if not units:
            return None
        current, done = revert(current, cv, units)
        reverted.update(dict.fromkeys(done))
        hallucination: HallucinationError | None = None
        try:
            await validator.validate_optimized(cv, current)
        except HallucinationError as caught:
            hallucination = caught
        problems = check_output(current, cv, job, scoring, dictionary, max_keyword_mentions)
        if hallucination is None and not problems:
            break
        error = hallucination if hallucination is not None else RuleViolationError(problems)
        also = tuple(problems) if hallucination is not None else ()
    else:
        return None
    if reverted_sentences(answer, list(reverted)) >= sentence_count(answer, cv):
        return None  # nothing of the rewrite would be left
    merged = apply_optimization(cv, current)
    final, restored = restore_missing(cv, merged, preservation_check(cv, merged))
    if restored:
        current = reflect_fallback(current, cv, restored)
    try:
        await validator.validate(cv, final)
    except HallucinationError:
        return None
    return current, final, [*reverted, *(unit for unit in restored if unit not in reverted)]


def _places_of_rejection(error: BaseException, also: tuple[str, ...]) -> list[str]:
    """Where a rejection found its problems: the places of its items, as text."""
    if isinstance(error, HallucinationError):
        wheres = [item.where for item in error.fabricated]
        wheres += [problem_place(problem) for problem in also]
        return wheres
    if isinstance(error, RuleViolationError):
        return [problem_place(problem) for problem in error.problems]
    return []
