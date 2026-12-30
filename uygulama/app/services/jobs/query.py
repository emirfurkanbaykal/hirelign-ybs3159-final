"""The search made from a CV: job titles and skills, nothing that identifies a person.

Only the *job titles* of the positions and the *technical skills* are used, cleaned. A name, an
e-mail, a phone number, an address, a company, a school: none of them is read here, so none of them
can reach a source. The words searched are given back to the person.
"""

import re

from app.core.jobs import JobQuery, JobSearchNoKeywordsError
from app.schemas.cv import CV

_MAX_TITLES = 2
_MAX_SKILLS = 5
_MAX_WORD_CHARS = 60
_LOOKS_PERSONAL = re.compile(r"@|https?://|www\.", re.IGNORECASE)
_MAX_DIGITS = 5  # "Python 3.12" is a skill; "0555 123 45 67" is a phone number


def _personal(text: str) -> bool:
    return bool(_LOOKS_PERSONAL.search(text)) or sum(c.isdigit() for c in text) > _MAX_DIGITS


def _clean(values: list[str | None], limit: int) -> tuple[str, ...]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        text = " ".join((value or "").split())
        if not text or len(text) > _MAX_WORD_CHARS or _personal(text):
            continue
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) == limit:
            break
    return tuple(out)


def build_query(
    cv: CV,
    *,
    location: str | None,
    limit: int,
    focus: str | None = None,
    work_mode: str = "any",
    level: str = "any",
    posted_within_days: int = 30,
) -> JobQuery:
    """Titles of the positions (the CV lists the newest first) and the first technical skills.

    Raises:
        JobSearchNoKeywordsError: The CV has no title and no skill to search with.
    """
    wanted = _clean([focus], 1)  # what the person asks for leads; the CV only adds hints
    titles = wanted or _clean([job.job_title for job in cv.work_experience], _MAX_TITLES)
    skills = _clean(list(cv.skills.technical_skills), _MAX_SKILLS)
    if not titles and not skills:
        raise JobSearchNoKeywordsError(
            "The CV has no job title or skill to search with. Add one in the review step."
        )
    place = " ".join((location or "").split()) or None
    if place and _personal(place):
        place = None
    return JobQuery(
        titles=titles,
        skills=skills,
        location=place,
        limit=limit,
        work_mode=work_mode,
        level=level,
        posted_within_days=posted_within_days,
    )


def keywords_of(query: JobQuery) -> list[str]:
    """What was searched, in the order it is shown to the person."""
    return [*query.titles, *query.skills]
