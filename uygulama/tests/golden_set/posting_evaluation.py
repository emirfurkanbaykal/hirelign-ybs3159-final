"""Comparing a parsed job posting with the human labels of the golden set (S2-2).

Every golden case labels its posting: which skills are required, which are only preferred, and
the minimum years of experience. This module checks what the job posting parser extracted
against those labels:

* each required skill must be in ``mandatory_skills`` and each preferred skill in
  ``preferred_skills``;
* a skill in the *other* list is "misfiled": the separation of the two lists is the point of
  the parser;
* the minimum years must be the labelled number.

A skill is recognised by its name or any alias, ignoring case, and also when it is part of a
longer item ("Strong Python skills" counts as Python): the parser is asked for short names, but
a slightly longer item is still the right skill. Items the labels do not mention are reported
as "unlabelled" for a human to look at; they do not fail a case, because the labels list the
requirements, not every word of the posting.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from app.core.text import fold
from app.schemas.job_posting import JobPosting
from tests.golden_set.checks import mentions
from tests.golden_set.schema import GoldenCase, SkillLabel


@dataclass(frozen=True, slots=True)
class PostingComparison:
    """How one parsed posting compares with the labels of its case.

    Attributes:
        case_id: The case this is about.
        mandatory_missed: Required skills not found in ``mandatory_skills``.
        preferred_missed: Preferred skills not found in ``preferred_skills``.
        misfiled: Skills found in the wrong list (preferred in mandatory or the reverse).
        years_ok: ``minimum_years_of_experience`` equals the label.
        unlabelled: Extracted skills that match no label (for review, not a failure).
        required_total: How many required skills the case labels.
        preferred_total: How many preferred skills the case labels.
    """

    case_id: str
    mandatory_missed: tuple[str, ...]
    preferred_missed: tuple[str, ...]
    misfiled: tuple[str, ...]
    years_ok: bool
    unlabelled: tuple[str, ...]
    required_total: int
    preferred_total: int

    @property
    def passed(self) -> bool:
        """Whether every labelled skill is in the right list and the years are right."""
        return (
            not (self.mandatory_missed or self.preferred_missed or self.misfiled) and self.years_ok
        )


def _is_skill(item: str, label: SkillLabel) -> bool:
    return fold(item) in {fold(term) for term in label.terms} or mentions(item, label.terms)


def _contains(items: Sequence[str], label: SkillLabel) -> bool:
    return any(_is_skill(item, label) for item in items)


def compare_posting(case: GoldenCase, posting: JobPosting) -> PostingComparison:
    """Compare ``posting`` (the parser's result for ``case.job``) with the case's labels."""
    labels = case.job.annotations
    required, preferred = labels.required_skills, labels.preferred_skills
    # A spoken language is typed as a language requirement, not as a skill: it counts in the
    # list of its kind (required or a plus) like any labelled skill.
    languages = posting.language_requirements
    mandatory_items = [
        *posting.mandatory_skills,
        *(item.name for item in languages if item.required),
    ]
    preferred_items = [
        *posting.preferred_skills,
        *(item.name for item in languages if not item.required),
    ]

    mandatory_missed = tuple(
        label.name for label in required if not _contains(mandatory_items, label)
    )
    preferred_missed = tuple(
        label.name for label in preferred if not _contains(preferred_items, label)
    )
    misfiled = tuple(
        [label.name for label in preferred if _contains(mandatory_items, label)]
        + [label.name for label in required if _contains(preferred_items, label)]
    )
    labelled = (*required, *preferred)
    unlabelled = tuple(
        item
        for item in (*mandatory_items, *preferred_items)
        if not any(_is_skill(item, label) for label in labelled)
    )
    expected_years = labels.min_years_experience
    found_years = posting.minimum_years_of_experience
    years_ok = found_years == expected_years if expected_years is not None else not found_years

    return PostingComparison(
        case_id=case.id,
        mandatory_missed=mandatory_missed,
        preferred_missed=preferred_missed,
        misfiled=misfiled,
        years_ok=years_ok,
        unlabelled=unlabelled,
        required_total=len(required),
        preferred_total=len(preferred),
    )


def recall(comparisons: Sequence[PostingComparison]) -> tuple[float | None, float | None]:
    """Share of labelled required and preferred skills that were found (``None``: none labelled)."""
    required = sum(item.required_total for item in comparisons)
    preferred = sum(item.preferred_total for item in comparisons)
    missed_required = sum(len(item.mandatory_missed) for item in comparisons)
    missed_preferred = sum(len(item.preferred_missed) for item in comparisons)
    return (
        (required - missed_required) / required if required else None,
        (preferred - missed_preferred) / preferred if preferred else None,
    )


def render_comparisons(comparisons: Sequence[PostingComparison]) -> list[str]:
    """Plain-text summary: recall, and every case that did not pass."""
    mandatory_recall, preferred_recall = recall(comparisons)

    def percent(value: float | None) -> str:
        return "n/a" if value is None else f"{value:.0%}"

    passed = sum(item.passed for item in comparisons)
    lines = [
        f"Postings: {len(comparisons)} · passed: {passed} · "
        f"required-skill recall: {percent(mandatory_recall)} · "
        f"preferred-skill recall: {percent(preferred_recall)} · "
        f"misfiled: {sum(len(item.misfiled) for item in comparisons)}"
    ]
    for item in comparisons:
        if item.passed:
            continue
        lines.append(f"  {item.case_id}:")
        if item.mandatory_missed:
            lines.append(f"    required skills not found: {list(item.mandatory_missed)}")
        if item.preferred_missed:
            lines.append(f"    preferred skills not found: {list(item.preferred_missed)}")
        if item.misfiled:
            lines.append(f"    in the wrong list: {list(item.misfiled)}")
        if not item.years_ok:
            lines.append("    minimum years differ from the label")
    return lines
