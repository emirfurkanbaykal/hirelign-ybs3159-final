"""Years of work experience of a CV.

The years are added up from the dates of the jobs. Rules, all of them conservative:

* Time that two jobs share is counted once (a part-time side job does not double the years).
* A job without a readable start date or without an end date is skipped: the score never
  assumes dates the CV does not state. ``Present`` means ``as_of``.
* A date written only as a year counts from January (start) or until December (end).
* If the CV lists jobs but none of them can be read, the years are *not verifiable*; that is
  reported as such and is not treated as zero years.
"""

import re
from dataclasses import dataclass
from datetime import date

from app.schemas.cv import CV

_DATE = re.compile(r"^(\d{4})(?:-(\d{2}))?$")


@dataclass(frozen=True, slots=True)
class ExperienceEstimate:
    """Years of experience found in a CV.

    Attributes:
        years: Total years (months / 12), overlapping time counted once.
        verifiable: ``False`` when the CV has jobs but none with readable dates.
    """

    years: float
    verifiable: bool


def _month_number(value: str | None, as_of: date, *, is_end: bool) -> int | None:
    """Months since year 0 for a CV date, or ``None`` if it cannot be read."""
    if value is None:
        return None
    if value == "Present":
        return as_of.year * 12 + as_of.month
    match = _DATE.match(value)
    if match is None:
        return None
    year = int(match.group(1))
    default_month = 12 if is_end else 1  # a bare year: January at the start, December at the end
    month = int(match.group(2)) if match.group(2) else default_month
    if not 1 <= month <= 12:
        return None
    return year * 12 + month


def estimate_experience(cv: CV, as_of: date) -> ExperienceEstimate:
    """Total years of work experience in ``cv``, where ``Present`` means ``as_of``."""
    spans: list[tuple[int, int]] = []
    for job in cv.work_experience:
        start = _month_number(job.start_date, as_of, is_end=False)
        end = _month_number(job.end_date, as_of, is_end=True)
        if start is not None and end is not None and end > start:
            spans.append((start, end))

    months = 0
    current_start = current_end = -1
    for start, end in sorted(spans):
        if current_end < 0 or start > current_end:
            months += current_end - current_start if current_end >= 0 else 0
            current_start, current_end = start, end
        else:
            current_end = max(current_end, end)
    months += current_end - current_start if current_end >= 0 else 0

    verifiable = not cv.work_experience or bool(spans)
    return ExperienceEstimate(years=months / 12, verifiable=verifiable)
