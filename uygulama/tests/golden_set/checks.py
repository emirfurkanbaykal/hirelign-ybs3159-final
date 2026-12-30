"""Integrity checks for the golden set: do the labels agree with the texts they describe?

A golden set is only useful if it is right. These checks catch the mistakes a reviewer
would miss: a skill labelled "missing" that the CV does mention, a required skill that the
posting never states, a "perfect match" with too little experience, real-looking personal
data. Every function returns a list of human-readable problems; an empty list means fine.
"""

import re
from collections.abc import Iterable, Iterator
from typing import Any, Literal

from app.core.logging_config import redact_text
from app.core.text import fold
from app.schemas.cv import CV
from tests.golden_set.schema import (
    GoldenCase,
    GoldenSet,
    MatchStatus,
    Scenario,
)

# --- dataset-wide rules -------------------------------------------------------------

MIN_CASES = 10
MIN_DISTINCT_JOB_TITLES = 10
REQUIRED_SCENARIOS = (
    Scenario.PERFECT_MATCH,
    Scenario.COMPLETE_MISMATCH,
    Scenario.PARTIAL_MISSING_CRITICAL,
    Scenario.TITLE_DIFFERS_SKILLS_MATCH,
)
# "Present" in a CV means this month, so experience calculations never depend on the clock.
REFERENCE_DATE = (2026, 10)

# --- privacy rules: everything in the file must be recognisably fictional -----------

ALLOWED_EMAIL_DOMAINS = ("example.com", "example.org", "example.net")  # reserved by RFC 2606
ALLOWED_SURNAMES = frozenset(
    {
        "Doe",
        "Roe",
        "Major",
        "Sample",
        "Example",
        "Örnek",
        "Deneme",
        "Kurgu",
        "Hayal",
        "Numune",
        "Taslak",
    }
)
ALLOWED_ORGANIZATION_PREFIXES = (
    "Acme",
    "Globex",
    "Initech",
    "Örnek",
    "Deneme",
    "Numune",
    "Kurgu",
    "Taslak",
    "Hayal",
)

_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_URL = re.compile(r"https?://|www\.", re.IGNORECASE)

# --- text helpers -------------------------------------------------------------------


def mentions(text: str, terms: Iterable[str]) -> bool:
    """Whether any term occurs in ``text`` as a whole word or phrase."""
    haystack = fold(text)
    return any(re.search(rf"(?<!\w){re.escape(fold(term))}(?!\w)", haystack) for term in terms)


def iter_strings(value: Any, path: str = "") -> Iterator[tuple[str, str]]:
    """Every string in nested dicts and lists, with a JSON-pointer-like path."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from iter_strings(item, f"{path}/{key}")
    elif isinstance(value, list | tuple):
        for index, item in enumerate(value):
            yield from iter_strings(item, f"{path}/{index}")


def cv_text(cv: CV) -> str:
    """All text of a CV in one string."""
    return "\n".join(text for _, text in iter_strings(cv.model_dump(mode="json")))


_TURKISH_WORDS = frozenset(
    {"ve", "bir", "için", "ile", "olarak", "deneyime", "deneyimi", "yil", "yili", "yillik"}
)
_ENGLISH_WORDS = frozenset({"and", "the", "for", "with", "of", "in", "to", "year", "years"})


def guess_language(text: str) -> Literal["tr", "en"] | None:
    """A rough guess from common words; ``None`` when there is no clear winner."""
    words = re.findall(r"\w+", fold(text))
    turkish = sum(word in _TURKISH_WORDS for word in words)
    english = sum(word in _ENGLISH_WORDS for word in words)
    if turkish == english:
        return None
    return "tr" if turkish > english else "en"


_DATE = re.compile(r"^(\d{4})(?:-(\d{2}))?$")


def _month_number(value: str | None) -> int | None:
    if value is None:
        return None
    if value == "Present":
        return REFERENCE_DATE[0] * 12 + REFERENCE_DATE[1]
    match = _DATE.match(value)
    if match is None:
        return None
    return int(match.group(1)) * 12 + (int(match.group(2)) if match.group(2) else 1)


def cv_experience_years(cv: CV) -> float:
    """Total years of work experience (entries with unreadable dates count as zero)."""
    months = 0
    for job in cv.work_experience:
        start, end = _month_number(job.start_date), _month_number(job.end_date)
        if start is not None and end is not None:
            months += max(0, end - start)
    return months / 12


def _title_overlap(left: str, right: str) -> float:
    left_words, right_words = set(fold(left).split()), set(fold(right).split())
    return len(left_words & right_words) / len(left_words | right_words)


# --- per-case checks ----------------------------------------------------------------


def case_consistency_problems(case: GoldenCase) -> list[str]:
    """Do the labels of one case agree with its job text and its CV?"""
    problems: list[str] = []
    annotations = case.job.annotations
    text = cv_text(case.cv)
    expected_missing = {fold(name) for name in case.expected_missing_critical_skills}

    for label in (*annotations.required_skills, *annotations.preferred_skills):
        if not mentions(case.job.description, label.terms):
            problems.append(f"{label.name!r} is labelled but the job description never mentions it")

    for label in annotations.required_skills:
        in_cv = mentions(text, label.terms)
        if fold(label.name) in expected_missing and in_cv:
            problems.append(f"{label.name!r} is expected to be missing, but the CV mentions it")
        if fold(label.name) not in expected_missing and not in_cv:
            problems.append(
                f"{label.name!r} is required and absent from the CV, but not listed as missing"
            )

    if not case.cv.work_experience:
        problems.append("the CV has no work experience")
    if not case.cv.skills.technical_skills:
        problems.append("the CV lists no technical skills")
    for index, job in enumerate(case.cv.work_experience):
        if _month_number(job.start_date) is None or _month_number(job.end_date) is None:
            problems.append(
                f"work_experience/{index} needs a start and end date (YYYY-MM or Present)"
            )

    years = cv_experience_years(case.cv)
    needed = annotations.min_years_experience
    if needed is not None and case.expected_status is MatchStatus.APPROVED and years < needed:
        problems.append(f"approved, but the CV has {years:.1f} years and the job needs {needed}")

    if case.cv.summary and (guess := guess_language(case.cv.summary)) not in (
        None,
        case.cv_language,
    ):
        problems.append(f"cv_language is {case.cv_language!r} but the summary reads like {guess!r}")
    if (guess := guess_language(case.job.description)) not in (None, case.job_language):
        problems.append(
            f"job_language is {case.job_language!r} but the posting reads like {guess!r}"
        )
    return problems


def scenario_problems(case: GoldenCase) -> list[str]:
    """Does the case live up to the scenario it claims?"""
    low, high = case.expected_score_range
    status = case.expected_status
    missing = {fold(name) for name in case.expected_missing_critical_skills}
    required = {fold(label.name) for label in case.job.annotations.required_skills}
    problems: list[str] = []

    def expect(condition: bool, message: str) -> None:
        if not condition:
            problems.append(f"{case.scenario.value}: {message}")

    text = cv_text(case.cv)
    preferred_absent = [
        label.name
        for label in case.job.annotations.preferred_skills
        if not mentions(text, label.terms)
    ]

    scenario = case.scenario
    if scenario is Scenario.PERFECT_MATCH:
        expect(low > 90, f"the score must be above 90, got {[low, high]}")
        expect(
            status is MatchStatus.APPROVED and not missing, "must be approved with nothing missing"
        )
        expect(
            not preferred_absent,
            f"every preferred skill must be in the CV, missing {preferred_absent}",
        )
    elif scenario is Scenario.STRONG_MATCH:
        expect(low >= 80 and high <= 92, f"the score must be in [80, 92], got {[low, high]}")
        expect(
            status is MatchStatus.APPROVED and not missing, "must be approved with nothing missing"
        )
        expect(
            bool(preferred_absent), "a preferred skill must be missing, else it is a perfect match"
        )
    elif scenario is Scenario.COMPLETE_MISMATCH:
        expect(high < 40, f"the score must be below 40, got {[low, high]}")
        expect(status is MatchStatus.LOCKED, "must be locked")
        expect(missing == required, "every required skill must be missing")
    elif scenario is Scenario.PARTIAL_MISSING_CRITICAL:
        expect(low >= 65 and high <= 79, f"the score must be in [65, 79], got {[low, high]}")
        expect(status is MatchStatus.WARNING_ACTIVE, "must be a warning")
        expect(len(missing) == 1, "exactly one critical skill must be missing")
    elif scenario is Scenario.TITLE_DIFFERS_SKILLS_MATCH:
        expect(
            status is MatchStatus.APPROVED and not missing, "must be approved with nothing missing"
        )
        closest = max(
            _title_overlap(case.job.title, job.job_title or "") for job in case.cv.work_experience
        )
        expect(closest < 0.5, f"a CV job title is too close to {case.job.title!r}")
    elif scenario is Scenario.CROSS_LANGUAGE_SYNONYMS:
        expect(case.cv_language != case.job_language, "CV and posting must differ in language")
        expect(
            status is MatchStatus.APPROVED and not missing, "must be approved with nothing missing"
        )
        expect(
            any(label.aliases for label in case.job.annotations.required_skills),
            "required skills need aliases in the other language",
        )
    elif scenario is Scenario.BOUNDARY_BELOW_WARNING:
        expect(status is MatchStatus.LOCKED, "must be locked")
        expect(len(missing) >= 2, "two or more critical skills must be missing")
    elif scenario is Scenario.BOUNDARY_ABOVE_APPROVED:
        expect(
            status is MatchStatus.APPROVED and low <= 82,
            "must be approved, touching the 80 threshold",
        )
        expect(not missing, "nothing may be missing")
    elif scenario is Scenario.EXPERIENCE_GAP:
        needed = case.job.annotations.min_years_experience
        expect(needed is not None and needed >= 5, "the posting must ask for at least 5 years")
        expect(not missing, "all required skills must be present")
        expect(status is not MatchStatus.APPROVED, "must not be approved")
        if needed is not None:
            expect(
                cv_experience_years(case.cv) <= needed - 3,
                "the CV must have at least 3 years less experience than required",
            )
    elif scenario is Scenario.ADJACENT_FIELD:
        expect(status is MatchStatus.LOCKED, "must be locked")
        expect(
            0 < len(missing) < len(required), "some, but not all, required skills must be missing"
        )
    return problems


# --- whole-file checks --------------------------------------------------------------


def coverage_problems(golden: GoldenSet) -> list[str]:
    """Does the file cover what the evaluation needs?"""
    problems: list[str] = []
    if len(golden.cases) < MIN_CASES:
        problems.append(
            f"the golden set needs at least {MIN_CASES} cases, it has {len(golden.cases)}"
        )
    present = {case.scenario for case in golden.cases}
    for scenario in REQUIRED_SCENARIOS:
        if scenario not in present:
            problems.append(f"no case covers the required scenario {scenario.value!r}")
    for status in MatchStatus:
        if not any(case.expected_status is status for case in golden.cases):
            problems.append(f"no case expects the status {status.value}")
    for field in ("cv_language", "job_language"):
        languages = {getattr(case, field) for case in golden.cases}
        if languages != {"tr", "en"}:
            problems.append(f"{field} must cover Turkish and English, found {sorted(languages)}")
    if not any(case.cv_language != case.job_language for case in golden.cases):
        problems.append("no case pairs a CV and a posting written in different languages")
    titles = {fold(case.job.title) for case in golden.cases}
    if len(titles) < MIN_DISTINCT_JOB_TITLES:
        problems.append(f"the cases need at least {MIN_DISTINCT_JOB_TITLES} different job titles")
    return problems


def privacy_problems(golden: GoldenSet) -> list[str]:
    """Is everything in the file recognisably fictional? (The file must hold no real person.)"""
    problems: list[str] = []
    for case in golden.cases:
        cv = case.cv
        organizations = [
            ("job.company", case.job.company),
            *(
                (f"work_experience/{i}/company", job.company)
                for i, job in enumerate(cv.work_experience)
            ),
            *(
                (f"education/{i}/institution", item.institution)
                for i, item in enumerate(cv.education)
            ),
            *(
                (f"certifications/{i}/issuer", item.issuer)
                for i, item in enumerate(cv.certifications)
            ),
        ]
        for where, name in organizations:
            if name is not None and not name.startswith(ALLOWED_ORGANIZATION_PREFIXES):
                problems.append(
                    f"{case.id}: {where} {name!r} does not start with a reserved fictional prefix"
                )

        full_name = cv.contact.full_name
        if full_name is not None and full_name.split()[-1] not in ALLOWED_SURNAMES:
            problems.append(
                f"{case.id}: contact name {full_name!r} does not use a reserved fictional surname"
            )
        for field in ("phone", "linkedin_url", "github_url", "website_url"):
            if getattr(cv.contact, field) is not None:
                problems.append(f"{case.id}: contact.{field} must stay empty in the golden set")

        for where, text in iter_strings(case.model_dump(mode="json"), f"{case.id}"):
            for email in _EMAIL.findall(text):
                if not email.lower().endswith(
                    tuple(f"@{domain}" for domain in ALLOWED_EMAIL_DOMAINS)
                ):
                    problems.append(f"{where}: e-mail address outside the reserved example domains")
            rest = _EMAIL.sub("", text)
            if _URL.search(rest):
                problems.append(f"{where}: contains a web address")
            if redact_text(rest) != rest:
                problems.append(
                    f"{where}: contains something that looks like a phone number, ID or IBAN"
                )
    return problems


def dataset_problems(golden: GoldenSet) -> list[str]:
    """Every problem of the whole file: coverage, privacy, and each case's consistency."""
    problems = coverage_problems(golden) + privacy_problems(golden)
    for case in golden.cases:
        problems += [f"{case.id}: {problem}" for problem in case_consistency_problems(case)]
        problems += [f"{case.id}: {problem}" for problem in scenario_problems(case)]
    return problems
