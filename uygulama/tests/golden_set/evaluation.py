"""Evaluating a matching engine against the golden set.

The engine under test (S2-4 semantic matching and S2-5 scoring) is not built yet. This module
fixes the contract it will be measured against, so it can be plugged in later without
changing the golden set or the comparison logic:

* an engine is anything with ``async match(cv, job) -> ObservedMatch`` (:class:`GoldenMatcher`);
* it receives only the CV and the posting *as the user entered it* (:class:`JobInput`): the
  human labels and the expected values never reach it;
* :func:`evaluate_golden_set` runs it over the cases and :func:`render_report` explains what
  went wrong in plain text.

A case passes when the score lies in the expected range, the status is the expected one, and
the reported missing critical skills are exactly the expected ones (skills are compared by
name or alias, ignoring case).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from app.core.exceptions import BaseAppException
from app.core.text import fold
from app.schemas.cv import CV
from tests.golden_set.schema import (
    GoldenCase,
    GoldenSet,
    JobInput,
    MatchStatus,
    Scenario,
    SkillLabel,
    status_for_score,
)


@dataclass(frozen=True, slots=True)
class ObservedMatch:
    """What an engine reports for one CV and posting.

    Attributes:
        score: The match score, 0 to 100.
        status: The traffic-light status the engine derived.
        missing_critical_skills: Required skills the engine found missing in the CV.
    """

    score: float
    status: MatchStatus
    missing_critical_skills: tuple[str, ...] = ()


class GoldenMatcher(Protocol):
    """The engine under test."""

    async def match(self, cv: CV, job: JobInput) -> ObservedMatch:
        """Score ``cv`` against ``job``."""
        ...


@dataclass(frozen=True, slots=True)
class CaseResult:
    """The verdict for one case.

    Attributes:
        case_id: The case this is about.
        scenario: The scenario the case tests.
        observed: What the engine reported (``None`` if it failed).
        score_ok: The score is inside the expected range.
        status_ok: The status is the expected one.
        missing_ok: Exactly the expected skills were reported missing.
        problems: One sentence per thing that went wrong; empty when the case passed.
        skills_found: Expected missing skills the engine reported.
        skills_unexpected: Skills the engine reported that were not expected.
        skills_overlooked: Expected missing skills the engine did not report.
    """

    case_id: str
    scenario: Scenario
    observed: ObservedMatch | None
    score_ok: bool
    status_ok: bool
    missing_ok: bool
    problems: tuple[str, ...]
    skills_found: int = 0
    skills_unexpected: int = 0
    skills_overlooked: int = 0

    @property
    def passed(self) -> bool:
        """Whether nothing went wrong."""
        return not self.problems


def canonical_skill(skill: str, labels: Sequence[SkillLabel]) -> str | None:
    """The name of the required skill an engine's wording refers to, if any."""
    folded = fold(skill)
    for label in labels:
        if folded in {fold(term) for term in label.terms}:
            return label.name
    return None


def judge(case: GoldenCase, observed: ObservedMatch) -> CaseResult:
    """Compare one observation with the case's expectations."""
    low, high = case.expected_score_range
    score_ok = low <= observed.score <= high
    status_ok = observed.status is case.expected_status
    problems: list[str] = []
    if not score_ok:
        problems.append(f"score {observed.score:g} is outside the expected range [{low}, {high}]")
    if not status_ok:
        problems.append(
            f"status {observed.status.value} differs from the expected {case.expected_status.value}"
        )
    if status_for_score(observed.score) is not observed.status:
        problems.append(
            f"status {observed.status.value} does not fit the score {observed.score:g} "
            f"(that score means {status_for_score(observed.score).value})"
        )

    labels = case.job.annotations.required_skills
    expected = {fold(name): name for name in case.expected_missing_critical_skills}
    reported: dict[str, str] = {}
    unknown: list[str] = []
    for skill in observed.missing_critical_skills:
        name = canonical_skill(skill, labels)
        if name is None:
            unknown.append(skill)
        else:
            reported[fold(name)] = name
    overlooked = sorted(expected[key] for key in expected.keys() - reported.keys())
    unexpected = sorted([reported[key] for key in reported.keys() - expected.keys()] + unknown)
    if overlooked:
        problems.append(f"expected missing skills not reported: {overlooked}")
    if unexpected:
        problems.append(f"missing skills reported that were not expected: {unexpected}")

    return CaseResult(
        case_id=case.id,
        scenario=case.scenario,
        observed=observed,
        score_ok=score_ok,
        status_ok=status_ok,
        missing_ok=not overlooked and not unexpected,
        problems=tuple(problems),
        skills_found=len(expected.keys() & reported.keys()),
        skills_unexpected=len(unexpected),
        skills_overlooked=len(overlooked),
    )


def _describe_error(error: Exception) -> str:
    """Name an engine failure without its message (a message could carry CV text)."""
    if isinstance(error, BaseAppException):
        return f"{type(error).__name__} [{error.code}]"
    return type(error).__name__


@dataclass(frozen=True, slots=True)
class EvaluationReport:
    """All verdicts of one evaluation run."""

    results: tuple[CaseResult, ...]

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(result.passed for result in self.results)

    @property
    def failed(self) -> int:
        return self.total - self.passed

    def _rate(self, count: int) -> float | None:
        return count / self.total if self.total else None

    @property
    def pass_rate(self) -> float | None:
        """Share of cases that passed completely."""
        return self._rate(self.passed)

    @property
    def score_in_range_rate(self) -> float | None:
        """Share of cases whose score was inside the expected range."""
        return self._rate(sum(result.score_ok for result in self.results))

    @property
    def status_accuracy(self) -> float | None:
        """Share of cases with the expected status."""
        return self._rate(sum(result.status_ok for result in self.results))

    @property
    def missing_skill_precision(self) -> float | None:
        """Of the skills reported missing, the share that really was (``None`` if none reported)."""
        found = sum(result.skills_found for result in self.results)
        reported = found + sum(result.skills_unexpected for result in self.results)
        return found / reported if reported else None

    @property
    def missing_skill_recall(self) -> float | None:
        """Of the skills that are missing, the share that was reported (``None`` if none are)."""
        found = sum(result.skills_found for result in self.results)
        expected = found + sum(result.skills_overlooked for result in self.results)
        return found / expected if expected else None

    def by_scenario(self) -> dict[str, tuple[int, int]]:
        """``{scenario: (passed, total)}`` in the order scenarios first appear."""
        counts: dict[str, tuple[int, int]] = {}
        for result in self.results:
            passed, total = counts.get(result.scenario.value, (0, 0))
            counts[result.scenario.value] = (passed + result.passed, total + 1)
        return counts


async def evaluate_case(case: GoldenCase, matcher: GoldenMatcher) -> CaseResult:
    """Run the engine on one case. An engine failure is a failed case, not a crash."""
    try:
        observed = await matcher.match(case.cv, case.job.to_input())
    except Exception as error:
        return CaseResult(
            case_id=case.id,
            scenario=case.scenario,
            observed=None,
            score_ok=False,
            status_ok=False,
            missing_ok=False,
            problems=(f"the engine failed: {_describe_error(error)}",),
            skills_overlooked=len(case.expected_missing_critical_skills),
        )
    return judge(case, observed)


async def evaluate_golden_set(
    golden: GoldenSet, matcher: GoldenMatcher, *, only: Sequence[str] | None = None
) -> EvaluationReport:
    """Run the engine on every case (or only the given ids), in file order.

    Raises:
        ValueError: If ``only`` names a case that does not exist.
    """
    cases = golden.cases
    if only is not None:
        unknown = sorted(set(only) - {case.id for case in cases})
        if unknown:
            raise ValueError(f"unknown case ids: {unknown}")
        cases = tuple(case for case in cases if case.id in set(only))
    return EvaluationReport(tuple([await evaluate_case(case, matcher) for case in cases]))


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0%}"


def render_report(report: EvaluationReport) -> list[str]:
    """A plain-text summary: totals, rates, results per scenario, and every problem."""
    lines = [
        f"Cases: {report.total} · passed: {report.passed} · failed: {report.failed} "
        f"· pass rate: {_percent(report.pass_rate)}",
        f"Score in expected range: {_percent(report.score_in_range_rate)} · "
        f"status accuracy: {_percent(report.status_accuracy)}",
        f"Missing skills: precision {_percent(report.missing_skill_precision)} · "
        f"recall {_percent(report.missing_skill_recall)}",
        "",
        "By scenario:",
    ]
    for scenario, (passed, total) in report.by_scenario().items():
        lines.append(f"  {scenario:<28} {passed}/{total}")
    failures = [result for result in report.results if not result.passed]
    if failures:
        lines += ["", "Problems:"]
        for result in failures:
            lines.append(f"  {result.case_id}:")
            lines += [f"    - {problem}" for problem in result.problems]
    return lines
