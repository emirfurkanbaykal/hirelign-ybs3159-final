"""Keyword stuffing: a required keyword repeated more often than a real CV would.

A lightweight frequency and density check on the sentences of the tailored CV (summary, bullet
points, descriptions) and on its skill lists. Only the keywords of the job posting are looked at,
under all their names (``k8s`` counts for ``Kubernetes``). A keyword is *stuffed* if

* it is named more than ``max_mentions_per_position`` times in one position (or in the summary, or
  more than once in the skills list), **or**
* it takes more than ``max_density`` of all the words of the sentences, with at least
  ``min_mentions_for_density`` mentions, and more than the original CV had.

Repetition that the *original* CV already had is not penalized: a Python developer who wrote
"Python" four times in one job did not game anything, so the allowed number in a place is the limit
or the original's own count, whichever is higher. A CV is never punished for its own history.

The check is pure arithmetic on text: no model, no randomness.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.schemas.cv import CV
from app.schemas.uplift import StuffedKeyword, StuffingReport
from app.services.hallucination.text import free_texts
from app.services.skills import SkillDictionary
from app.services.skills.evidence import count_mentions, surface_forms
from app.services.skills.matching import skill_key

_WORD = re.compile(r"\w+")
SKILLS_GROUP = "skills"
OVERALL = "overall"


@dataclass(frozen=True, slots=True)
class StuffingConfig:
    """The limits of the stuffing check (see the module docstring).

    Raises:
        ValueError: A value is out of range.
    """

    max_mentions_per_position: int = 2
    max_density: float = 0.04
    min_words_for_density: int = 80
    min_mentions_for_density: int = 4
    penalty_per_keyword: int = 5
    max_penalty: int = 25

    def __post_init__(self) -> None:
        if self.max_mentions_per_position < 1:
            raise ValueError("max_mentions_per_position must be at least 1")
        if not 0 < self.max_density <= 1:
            raise ValueError("max_density must be between 0 and 1")
        if self.min_words_for_density < 1 or self.min_mentions_for_density < 1:
            raise ValueError("the density minimums must be at least 1")
        if self.penalty_per_keyword < 0 or self.max_penalty < self.penalty_per_keyword:
            raise ValueError("the penalty must not be negative and the cap must hold one penalty")


DEFAULT_STUFFING = StuffingConfig()


def _groups(cv: CV) -> dict[str, list[str]]:
    """The texts of a CV by place: the summary, each position, each project, the skill lists."""
    groups: dict[str, list[str]] = {}
    for where, text in free_texts(cv):
        groups.setdefault(where.split(".")[0], []).append(text)
    skills = [*cv.skills.technical_skills, *cv.skills.soft_skills]
    if skills:
        groups[SKILLS_GROUP] = skills
    return groups


def _count(texts: Sequence[str], forms: Sequence[str]) -> int:
    return sum(count_mentions(text, forms) for text in texts)


def detect_keyword_stuffing(
    original: CV,
    optimized: CV,
    keywords: Sequence[str],
    dictionary: SkillDictionary,
    config: StuffingConfig = DEFAULT_STUFFING,
) -> StuffingReport:
    """The stuffed keywords of ``optimized`` (compared with ``original``) and their penalty."""
    new_groups, old_groups = _groups(optimized), _groups(original)
    words = sum(
        len(_WORD.findall(text))
        for place, texts in new_groups.items()
        if place != SKILLS_GROUP
        for text in texts
    )
    stuffed: list[StuffedKeyword] = []
    seen: set[str] = set()
    for keyword in keywords:
        identity = skill_key(keyword) or keyword.casefold()
        if identity in seen:
            continue
        seen.add(identity)
        forms = surface_forms(keyword, dictionary)

        flagged = False
        total_new = total_old = 0
        for place, texts in new_groups.items():
            mentions = _count(texts, forms)
            before = _count(old_groups.get(place, []), forms)
            if place != SKILLS_GROUP:
                total_new += mentions
                total_old += before
            limit = 1 if place == SKILLS_GROUP else config.max_mentions_per_position
            allowed = max(limit, before)
            if mentions > allowed and not flagged:
                stuffed.append(
                    StuffedKeyword(keyword=keyword, mentions=mentions, allowed=allowed, where=place)
                )
                flagged = True
        if (
            not flagged
            and words >= config.min_words_for_density
            and total_new >= config.min_mentions_for_density
            and total_new > total_old
            and total_new / words > config.max_density
        ):
            stuffed.append(
                StuffedKeyword(
                    keyword=keyword, mentions=total_new, allowed=total_old, where=OVERALL
                )
            )

    penalty = min(config.max_penalty, config.penalty_per_keyword * len(stuffed))
    return StuffingReport(detected=bool(stuffed), keywords=stuffed, penalty=penalty)
