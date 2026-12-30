"""A quick, free first look at how a listing fits a CV: a three-step label, no number.

The web search is a *discovery* layer: fast, many results, no model call per listing. So this check
runs **in the process only**: no parsing of the posting, no embeddings, no judge. It compares what
the CV says about itself (the titles of its positions, the wanted role, its technical skills) with
the title and the short text the source gave for the listing. A title that is the same job in
Turkish and English counts as the same words (``titles.py``).

* ``high``   → "Çok Uyumlu"
* ``medium`` → "Orta Uyumlu"
* ``low``    → "Az Uyumlu"
* ``low`` with the label "Düşük İlgi": the check had too little to go on (no CV words, or a listing
  with no text whose title says nothing). It is the worst case and it never fails: a listing is
  never shown as "not scored".

The exact score (and the traffic light ``APPROVED`` / ``WARNING_ACTIVE`` / ``LOCKED``) is made
elsewhere, by the full analysis of the posting: when the person picks a listing, or by the browser
extension. This label is only a hint for what to open first.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from app.core.jobs import JobHit
from app.schemas.cv import CV
from app.services.jobs.titles import jobs_in, same_words

CompatibilityLevel = Literal["low", "medium", "high"]

LABELS: dict[CompatibilityLevel, str] = {
    "low": "Az Uyumlu",
    "medium": "Orta Uyumlu",
    "high": "Çok Uyumlu",
}
FALLBACK_LABEL = "Düşük İlgi"

HIGH_FROM = 0.6  # the share of the evidence that must fit for "high"
MEDIUM_FROM = 0.3
_TITLE_WEIGHT = 0.45  # with skills known: the title counts less than the skills together
_SKILLS_FULL = 4  # this many of the CV's skills in the text is a full fit
_THIN_TEXT = 60  # a text shorter than this (characters) says nothing about skills
_MAX_SKILLS = 40
_MAX_TITLES = 3
_STOP = frozenset({"and", "the", "for", "ile", "ve", "bir", "of", "at", "in", "to"})
_ASCII = str.maketrans("çğöşü", "cgosu")
_TOKEN = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class Compatibility:
    """The label of one listing. ``rank`` only orders listings (best first); it is never shown."""

    level: CompatibilityLevel
    label: str
    rank: float


FALLBACK = Compatibility("low", FALLBACK_LABEL, -1.0)


@dataclass(frozen=True)
class CvTerms:
    """What of a CV is compared: wanted role and position titles as word sets, skills as words.

    ``jobs`` holds, for each of the titles, the known jobs it names (``titles.jobs_in``).
    """

    titles: tuple[frozenset[str], ...]
    skills: tuple[str, ...]
    jobs: tuple[Mapping[str, frozenset[str]], ...] = ()

    @property
    def empty(self) -> bool:
        return not self.titles and not self.skills


def fold(text: str) -> str:
    """Lower case without Turkish marks (İ, I, ı and i are one letter; ç is c, ...)."""
    plain = text.replace("İ", "i").casefold().replace("\u0307", "").replace("ı", "i")
    return plain.translate(_ASCII)


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(fold(text))


def _words(text: str) -> frozenset[str]:
    return frozenset(w for w in _tokens(text) if len(w) >= 3 and w not in _STOP)


def cv_terms(cv: CV, focus: str | None = None) -> CvTerms:
    """The titles (the wanted role first) and skills of a CV, once for a whole search."""
    raw = [focus, *(job.job_title for job in cv.work_experience)]
    titles: dict[frozenset[str], dict[str, frozenset[str]]] = {}
    for value in raw:
        words = _words(value or "")
        if words:  # "İK Uzmanı" and "BT Uzmanı" are one word set here: the jobs of both are kept
            titles.setdefault(words, {}).update(jobs_in(_tokens(value or "")))
        if len(titles) == _MAX_TITLES:
            break
    skills: list[str] = []
    for skill in cv.skills.technical_skills:
        key = " ".join(fold(skill or "").split())
        if len(key) >= 2 and key not in skills:
            skills.append(key)
        if len(skills) == _MAX_SKILLS:
            break
    return CvTerms(tuple(titles), tuple(skills), tuple(titles.values()))


def _has(text: str, skill: str) -> bool:
    """The skill as a whole word or phrase (``java`` is not in ``javascript``; ``c++`` is)."""
    return re.search(rf"(?<![a-z0-9+#]){re.escape(skill)}(?![a-z0-9+#])", text) is not None


def _level(share: float) -> CompatibilityLevel:
    return "high" if share >= HIGH_FROM else "medium" if share >= MEDIUM_FROM else "low"


def precheck(terms: CvTerms, hit: JobHit) -> Compatibility:
    """The label of a listing. It cannot fail: whatever goes wrong gives ``Düşük İlgi``."""
    try:
        return _precheck(terms, hit)
    except Exception:  # a hint must never break the search or leave a listing without a label
        return FALLBACK


def _title_share(terms: CvTerms, title: str) -> float:
    """How much of the best fitting CV title the posting's title says, in either language."""
    tokens, words = _tokens(title), _words(title)
    jobs = terms.jobs or ({},) * len(terms.titles)
    return max(
        (
            len((role & words) | same_words(known, role, tokens)) / len(role)
            for role, known in zip(terms.titles, jobs, strict=True)
        ),
        default=0.0,
    )


def _precheck(terms: CvTerms, hit: JobHit) -> Compatibility:
    if terms.empty:
        return FALLBACK
    title = _title_share(terms, hit.title)
    body = fold(" ".join(part for part in (hit.title, hit.snippet) if part))
    if len(hit.snippet or "") < _THIN_TEXT:
        # No text to read the skills from: only the title speaks, and half as loudly.
        if not terms.titles or title == 0:
            return FALLBACK
        share = title * 0.5
    else:
        found = sum(1 for skill in terms.skills if _has(body, skill))
        skills = min(1.0, found / min(len(terms.skills), _SKILLS_FULL)) if terms.skills else None
        if skills is None:
            share = title
        elif not terms.titles:
            share = skills
        else:
            share = _TITLE_WEIGHT * title + (1 - _TITLE_WEIGHT) * skills
    level = _level(share)
    return Compatibility(level, LABELS[level], share)
