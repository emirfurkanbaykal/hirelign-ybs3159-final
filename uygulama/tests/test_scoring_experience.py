"""Tests for the years of experience of a CV."""

import random
from datetime import date
from typing import Any

import pytest

from app.schemas.cv import CV
from app.services.scoring import ExperienceEstimate, estimate_experience
from tests.golden_set.checks import cv_experience_years
from tests.golden_set.loader import bundled_golden_set
from tests.golden_set.scoring_adapter import GOLDEN_AS_OF

AS_OF = date(2026, 10, 1)


def cv_with(*jobs: tuple[str | None, str | None]) -> CV:
    entries: list[dict[str, Any]] = [
        {"company": f"Acme {n}", "job_title": "Developer", "start_date": start, "end_date": end}
        for n, (start, end) in enumerate(jobs)
    ]
    return CV.model_validate({"work_experience": entries})


def years(*jobs: tuple[str | None, str | None]) -> float:
    return estimate_experience(cv_with(*jobs), AS_OF).years


def test_one_job_counts_from_its_start_to_its_end() -> None:
    assert years(("2020-01", "2022-01")) == pytest.approx(2.0)


def test_present_means_the_given_date_not_the_calendar() -> None:
    assert years(("2024-10", "Present")) == pytest.approx(2.0)
    assert estimate_experience(
        cv_with(("2024-10", "Present")), date(2027, 10, 1)
    ).years == pytest.approx(3.0)
    assert estimate_experience(
        cv_with(("2024-10", "Present")), date(2025, 4, 30)
    ).years == pytest.approx(0.5)


def test_a_turkish_ongoing_job_counts_as_present() -> None:
    cv = CV.model_validate(
        {
            "work_experience": [
                {
                    "company": "A",
                    "job_title": "B",
                    "start_date": "2024-10",
                    "end_date": "Devam ediyor",
                }
            ]
        }
    )

    assert estimate_experience(cv, AS_OF).years == pytest.approx(2.0)


def test_jobs_one_after_the_other_add_up() -> None:
    assert years(("2018-01", "2020-01"), ("2021-01", "2023-07")) == pytest.approx(4.5)


def test_time_that_two_jobs_share_is_counted_once() -> None:
    assert years(("2020-01", "2022-01"), ("2021-01", "2023-01")) == pytest.approx(3.0)


def test_a_job_inside_another_adds_nothing() -> None:
    assert years(("2020-01", "2024-01"), ("2021-06", "2022-06")) == pytest.approx(4.0)


def test_jobs_that_follow_each_other_without_a_gap_add_up() -> None:
    assert years(("2020-01", "2022-01"), ("2022-01", "2024-01")) == pytest.approx(4.0)


def test_the_order_of_the_jobs_does_not_matter() -> None:
    jobs = [
        ("2015-03", "2016-09"),
        ("2016-01", "2018-01"),
        ("2019-05", "2021-05"),
        ("2020-01", "2020-06"),
    ]
    expected = years(*jobs)

    for seed in range(5):
        shuffled = jobs[:]
        random.Random(seed).shuffle(shuffled)
        assert years(*shuffled) == pytest.approx(expected)


def test_a_date_written_only_as_a_year_runs_from_january_to_december() -> None:
    assert years(("2018", "2020")) == pytest.approx((2020 * 12 + 12 - (2018 * 12 + 1)) / 12)
    assert years(("2020-06", "2022")) == pytest.approx((2022 * 12 + 12 - (2020 * 12 + 6)) / 12)


@pytest.mark.parametrize(
    "job",
    [
        (None, "2022-01"),
        ("2020-01", None),
        (None, None),
        ("last spring", "2022-01"),
        ("2020-13", "2022-01"),
        ("2022-01", "2020-01"),
        ("2020-01", "2020-01"),
    ],
    ids=[
        "no-start",
        "no-end",
        "no-dates",
        "unreadable",
        "month-13",
        "ends-before-it-starts",
        "zero-length",
    ],
)
def test_a_job_whose_dates_cannot_be_used_adds_nothing(job: tuple[str | None, str | None]) -> None:
    assert years(job, ("2020-01", "2021-01")) == pytest.approx(1.0)


def test_a_job_without_an_end_date_is_never_assumed_to_be_current() -> None:
    assert years(("2015-01", None)) == 0.0


def test_a_cv_without_any_job_has_zero_verified_years() -> None:
    assert estimate_experience(CV(), AS_OF) == ExperienceEstimate(0.0, True)


def test_jobs_without_any_readable_date_make_the_years_unverifiable() -> None:
    estimate = estimate_experience(cv_with((None, None), ("last spring", "never")), AS_OF)

    assert estimate == ExperienceEstimate(0.0, False)


def test_one_readable_job_is_enough_to_verify() -> None:
    estimate = estimate_experience(cv_with((None, None), ("2020-01", "2021-01")), AS_OF)

    assert estimate.verifiable and estimate.years == pytest.approx(1.0)


def test_the_estimate_agrees_with_the_golden_set_labels() -> None:
    for case in bundled_golden_set().cases:
        estimate = estimate_experience(case.cv, GOLDEN_AS_OF)

        assert estimate.verifiable
        assert estimate.years == pytest.approx(cv_experience_years(case.cv)), case.id
