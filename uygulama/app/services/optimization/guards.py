"""Deterministic checks of the model's answer against the original CV and the gap analysis.

The prompt tells the model not to invent anything; these checks make sure that it did not. They
are plain string and set logic (no model), so they cannot be talked out of a decision. What they
check, in the order of the rules in the prompt:

* **Lacking requirements** (the missing critical skills and improvable points of the scoring step)
  appear nowhere in the output, under any of their names (abbreviations, translations). A
  requirement the candidate's own words already contain is not "lacking" and is not forbidden.
* **Confirmed skills** (S7-6: skills the person added and confirmed, ``skills.user_attested``) are
  treated the same way in the text: they may be listed, but the summary and the bullet points may
  not mention them, unless the candidate's own words (outside the skill lists) already do.
* **Numbers** in a rewritten bullet (metrics, amounts, years) all occur in the original position.
  A number the original does not contain is an invented metric.
* **Structure**: every position once, in order, with its company and title unchanged; no
  invented bullets (a position without bullets stays without); no dropped bullets (every original
  bullet is covered); no more bullets than the original; no summary unless the CV has one.
* **Keywords**: ``keywords_used`` names job keywords that are really in the bullet's text.
* **Tone**: none of the ``BUZZWORDS`` (unless the CV already uses them), no exclamation marks, no
  bullet longer than the limit.

What they do **not** check: whether a sentence is *true*. A model that reorders facts into a
misleading claim, or names a new person or place, is not caught by string logic; that needs a
reviewer or a further check on top of these.

The messages returned are sent back to the model as feedback. They name the offending term, the
number or the position, never more of the CV than needed.
"""

from dataclasses import dataclass
from typing import Literal

from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.optimization import (
    MAX_BULLET_CHARS,
    MAX_SUMMARY_CHARS,
    OptimizedBullet,
    OptimizedCV,
)
from app.schemas.scoring import ScoringResult
from app.services.hallucination.text import (
    attested_languages,
    attested_skills,
    original_text,
    without_attested,
)
from app.services.languages import language_names
from app.services.optimization.prompts import BUZZWORDS
from app.services.skills import SkillDictionary
from app.services.skills.evidence import count_mentions, surface_forms
from app.services.skills.matching import ascii_fold, contains_term, numbers_in, skill_key

MAX_PROBLEMS = 15  # more reasons would only bury the first ones
MAX_KEYWORD_MENTIONS = 2  # per position or summary: the limit the stuffing penalty uses (S8-3b)


def _repeated_keywords(
    where: str,
    texts: list[str],
    original_texts: list[str],
    keywords: list[str],
    dictionary: SkillDictionary,
    limit: int,
) -> list[str]:
    """Problems for job keywords named more often than a real CV would, in one place.

    The same limit as the stuffing penalty of the score (``app.services.uplift.stuffing``): more
    than two mentions in the place, unless the original already had more. Finding it here makes
    the model rewrite the place, instead of the score losing points afterwards.
    """
    problems: list[str] = []
    seen: set[str] = set()
    for keyword in keywords:
        identity = _skill_identity(keyword, dictionary)
        if identity in seen:
            continue
        seen.add(identity)
        forms = surface_forms(keyword, dictionary)
        mentions = sum(count_mentions(text, forms) for text in texts)
        allowed = max(limit, sum(count_mentions(text, forms) for text in original_texts))
        if mentions > allowed:
            problems.append(
                f"{where}: names the keyword '{keyword}' {mentions} times; use it at most "
                f"{allowed} times in one place and vary the wording; never stuff keywords"
            )
    return problems


def _skill_identity(term: str, dictionary: SkillDictionary) -> str:
    entry = dictionary.lookup(term)
    return entry.canonical if entry is not None else (skill_key(term) or ascii_fold(term))


# --- what is forbidden, what is usable ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ForbiddenTerm:
    """A requirement the candidate lacks, and every way it could be written.

    Attributes:
        requirement: The requirement in the employer's words.
        kind: ``mandatory`` (a missing critical skill), ``preferred`` (an improvable point) or
            ``attested`` (a skill the person confirmed: it may be listed, never written about).
        forms: The requirement, its standard name and its aliases.
    """

    requirement: str
    kind: Literal["mandatory", "preferred", "attested"]
    forms: tuple[str, ...]


def forbidden_terms(
    cv: CV, scoring: ScoringResult, dictionary: SkillDictionary
) -> list[ForbiddenTerm]:
    """The requirements the candidate lacks, which must not appear in the tailored CV.

    A requirement that the candidate's own text already contains (in any of its forms) is left
    out: the scoring step looked at the skill lists only, and a bullet that really says
    "Kubernetes" must not be rewritten away.
    """
    text = original_text(cv)
    found: list[ForbiddenTerm] = []
    for kind, items in (
        ("mandatory", scoring.missing_critical_skills),
        ("preferred", scoring.improvable_points),
    ):
        for item in items:
            forms = surface_forms(item, dictionary)
            if not any(contains_term(text, form) for form in forms):
                found.append(ForbiddenTerm(item, kind, forms))  # type: ignore[arg-type]
    # A confirmed skill is listed, so scoring does not miss it; but the CV does not *show* it.
    shown = original_text(without_attested(cv))
    for item in attested_skills(cv):
        forms = surface_forms(item, dictionary)
        if not any(contains_term(shown, form) for form in forms):
            found.append(ForbiddenTerm(item, "attested", forms))
    # The same for a confirmed language: it is in the Languages section, no sentence is about it.
    for item in attested_languages(cv):
        forms = tuple(dict.fromkeys([item, *language_names(item)]))
        if not any(contains_term(shown, form) for form in forms):
            found.append(ForbiddenTerm(item, "attested", forms))
    return found


def usable_keywords(
    job: JobPosting, forbidden: list[ForbiddenTerm], dictionary: SkillDictionary
) -> list[str]:
    """The job's mandatory and preferred skills that the candidate is not lacking.

    A confirmed skill is not usable either: the text may not be written around it.
    """
    lacking = {_skill_identity(item.requirement, dictionary) for item in forbidden}
    keywords = dict.fromkeys([*job.mandatory_skills, *job.preferred_skills])
    return [word for word in keywords if _skill_identity(word, dictionary) not in lacking]


# --- the checks -----------------------------------------------------------------------------------


def check_output(
    optimized: OptimizedCV,
    cv: CV,
    job: JobPosting,
    scoring: ScoringResult,
    dictionary: SkillDictionary,
    max_keyword_mentions: int = MAX_KEYWORD_MENTIONS,
) -> list[str]:
    """Why ``optimized`` breaks the rules (empty if it follows all of them).

    ``max_keyword_mentions`` is how often a job keyword may be named in one place (the limit of
    the stuffing check of the score, a setting).
    """
    problems: list[str] = []
    forbidden = forbidden_terms(cv, scoring, dictionary)
    cv_text = original_text(cv)
    job_identities = {
        _skill_identity(word, dictionary)
        for word in (*job.mandatory_skills, *job.preferred_skills, *job.soft_skills)
    }

    def check_text(where: str, text: str) -> None:
        for item in forbidden:
            if any(contains_term(text, form) for form in item.forms):
                if item.kind == "attested":
                    problems.append(
                        f"{where}: mentions '{item.requirement}', a skill that is only listed in "
                        "the skills section; remove it and every synonym or hint of it"
                    )
                else:
                    problems.append(
                        f"{where}: mentions '{item.requirement}', a requirement the candidate "
                        "lacks; remove it and every synonym or hint of it"
                    )
        for word in BUZZWORDS:
            if contains_term(text, word) and not contains_term(cv_text, word):
                problems.append(f"{where}: uses the buzzword '{word}'; use plain, factual wording")
        if "!" in text:
            problems.append(f"{where}: contains an exclamation mark")

    keywords = list(dict.fromkeys([*job.mandatory_skills, *job.preferred_skills]))

    def check_bullets(
        where: str,
        noun: str,
        original_bullets: list[str],
        rewritten: list[OptimizedBullet],
        allowed_numbers: set[str],
    ) -> None:
        """The rules for the bullets of one position or one project."""
        count = len(original_bullets)
        if count == 0 and rewritten:
            problems.append(f"{where}: the original {noun} has no bullet points; leave it empty")
        elif count > 0 and not rewritten:
            problems.append(f"{where}: the original bullet points must not be dropped")
        elif len(rewritten) > count:
            problems.append(
                f"{where}: has {len(rewritten)} bullet points but the original has only {count}"
            )

        covered: set[int] = set()
        for number, bullet in enumerate(rewritten):
            spot = f"{where}.bullet_points[{number}]"
            bad_sources = [i for i in bullet.source_bullets if not 0 <= i < count]
            if bad_sources:
                problems.append(f"{spot}: source_bullets {bad_sources} do not exist in this {noun}")
            covered.update(i for i in bullet.source_bullets if 0 <= i < count)
            check_text(spot, bullet.text)
            if len(bullet.text) > MAX_BULLET_CHARS:
                problems.append(f"{spot}: longer than {MAX_BULLET_CHARS} characters")
            extra_numbers = sorted(numbers_in(bullet.text) - allowed_numbers)
            if extra_numbers:
                problems.append(
                    f"{spot}: contains number(s) {', '.join(extra_numbers)} that are not in the "
                    f"original bullet points of this {noun}; never invent metrics"
                )
            for keyword in bullet.keywords_used:
                if not contains_term(bullet.text, keyword):
                    problems.append(
                        f"{spot}: keywords_used lists '{keyword}', which is not in the text"
                    )
                elif _skill_identity(keyword, dictionary) not in job_identities:
                    problems.append(
                        f"{spot}: keywords_used lists '{keyword}', which is not a job keyword"
                    )
        problems.extend(
            _repeated_keywords(
                where,
                [bullet.text for bullet in rewritten],
                original_bullets,
                keywords,
                dictionary,
                max_keyword_mentions,
            )
        )
        missing_sources = sorted(set(range(count)) - covered) if rewritten else []
        if missing_sources:
            problems.append(
                f"{where}: original bullet point(s) {missing_sources} are not covered by any "
                "rewritten bullet; nothing may be dropped"
            )

    # summary
    if optimized.summary:
        if not cv.summary:
            problems.append("summary: the CV has no summary, so summary must be null")
        else:
            check_text("summary", optimized.summary)
            problems.extend(
                _repeated_keywords(
                    "summary",
                    [optimized.summary],
                    [cv.summary],
                    keywords,
                    dictionary,
                    max_keyword_mentions,
                )
            )
            longest = max(MAX_SUMMARY_CHARS, len(cv.summary))  # a long one may stay as long
            if len(optimized.summary) > longest:
                problems.append(f"summary: longer than {longest} characters")
            extra = sorted(numbers_in(optimized.summary) - numbers_in(cv.summary))
            if extra:
                problems.append(
                    f"summary: contains number(s) {', '.join(extra)} not in the original"
                )

    # positions
    expected = list(range(len(cv.work_experience)))
    got = [experience.source_index for experience in optimized.work_experience]
    if got != expected:
        problems.append(
            f"work_experience: must contain every position exactly once in the original order "
            f"(source_index {expected}), got {got}"
        )
        return problems[:MAX_PROBLEMS]

    for index, (original, rewritten) in enumerate(
        zip(cv.work_experience, optimized.work_experience, strict=True)
    ):
        where = f"work_experience[{index}]"
        if ascii_fold(rewritten.company or "") != ascii_fold(original.company or ""):
            problems.append(f"{where}: company must be copied exactly from the original position")
        if ascii_fold(rewritten.job_title or "") != ascii_fold(original.job_title or ""):
            problems.append(f"{where}: job_title must be copied exactly from the original position")

        known = [original.company, original.job_title, original.start_date, original.end_date]
        check_bullets(
            where,
            "position",
            original.bullet_points,
            rewritten.bullet_points,
            numbers_in(" ".join([*(item or "" for item in known), *original.bullet_points])),
        )

    # projects: one the answer leaves out keeps its own text, so nothing is lost with it
    for entry in optimized.projects:
        where = f"projects[{entry.source_index}]"
        if entry.source_index >= len(cv.projects):
            problems.append(f"projects: there is no project with source_index {entry.source_index}")
            continue
        project = cv.projects[entry.source_index]
        if entry.name and ascii_fold(entry.name) != ascii_fold(project.name):
            problems.append(f"{where}: name must be copied exactly from the original project")
        if not entry.bullet_points:
            continue
        about = [project.name, project.description, project.start_date, project.end_date]
        check_bullets(
            where,
            "project",
            project.bullet_points,
            entry.bullet_points,
            numbers_in(
                " ".join(
                    [
                        *(item or "" for item in about),
                        *project.technologies,
                        *project.bullet_points,
                    ]
                )
            ),
        )
    return problems[:MAX_PROBLEMS]
