"""The critical-skill penalty has a limit (S8-1), and the manual runs that showed why.

Before: every missing mandatory skill cost 10 points with no end, so a CV that met half of the
mandatory skills lost 60 points to the penalty and the score fell to 0. The same CV and posting gave
40, 0, 27, 98 and 79 on five runs because the model's answers differed a little; with no limit,
those small differences became big ones. Now the penalty stops at 30 (three missing skills).

The counts below are the real ones of those runs (from the log lines "scored score=... mandatory=
../.. preferred=../.."); the data is only numbers: no CV, no posting, no skill name.
"""

import pytest

from app.services.scoring import DEFAULT_CONFIG, ScoringConfig
from tests.match_failures import MANUAL_RUNS, ManualRun
from tests.test_scoring_formula import group, run

UNLIMITED = ScoringConfig(critical_penalty_max=1_000_000.0)  # the formula as it was before S8-1

# The score each run gets now (the score it got then is in tests/match_failures.py).
SCORE_NOW = {
    "run 1": 40,
    "run 2: the zero": 22,
    "run 3": 37,
    "run 4: the best reading": 98,
    "run 5: one skill missing": 79,
}


@pytest.mark.parametrize("run_of_the_page", MANUAL_RUNS, ids=[item.name for item in MANUAL_RUNS])
def test_the_manual_runs_before_and_after(run_of_the_page: ManualRun) -> None:
    mandatory = group("m", run_of_the_page.mandatory_total, run_of_the_page.mandatory_met)
    preferred = group("p", run_of_the_page.preferred_total, run_of_the_page.preferred_met)

    # The formula as it was gives the numbers of the runs; the formula as it is, the new ones.
    assert run(mandatory, preferred, config=UNLIMITED).score == run_of_the_page.score_then
    assert run(mandatory, preferred).score == SCORE_NOW[run_of_the_page.name]


def test_a_cv_that_meets_everything_is_not_touched() -> None:
    assert run(group("m", 12, 12), group("p", 12, 12), config=UNLIMITED).score == 100
    assert run(group("m", 12, 12), group("p", 12, 12)).score == 100


def test_the_zero_was_the_penalty_alone() -> None:
    """Half of the mandatory skills met: the coverage said 52, the penalty took 60 of it."""
    mandatory, preferred = group("m", 12, 6), group("p", 12, 7)
    before = run(mandatory, preferred, config=UNLIMITED).breakdown
    after = run(mandatory, preferred).breakdown

    assert round(before.skill_score, 1) == round(after.skill_score, 1) == 51.7
    assert before.critical_penalty == 60.0
    assert after.critical_penalty == 30.0


# === the curve ========================================================================


@pytest.mark.parametrize(
    ("missing_count", "penalty"),
    [(0, 0.0), (1, 10.0), (2, 20.0), (3, 30.0), (4, 30.0), (6, 30.0), (12, 30.0)],
)
def test_ten_points_for_each_missing_skill_up_to_thirty(missing_count: int, penalty: float) -> None:
    result = run(group("m", 12, 12 - missing_count), group("p", 4, 4))

    assert result.breakdown.critical_penalty == penalty


def test_the_limit_is_a_setting_of_the_formula() -> None:
    assert DEFAULT_CONFIG.critical_penalty == 10.0 and DEFAULT_CONFIG.critical_penalty_max == 30.0
    strict = ScoringConfig(critical_penalty_max=50.0)

    assert (
        run(group("m", 12, 4), group("p", 4, 4), config=strict).breakdown.critical_penalty == 50.0
    )


def test_a_limit_of_one_penalty_is_allowed_and_a_smaller_one_is_not() -> None:
    one = ScoringConfig(critical_penalty=10.0, critical_penalty_max=10.0)
    assert run(group("m", 6, 2), group("p", 2, 2), config=one).breakdown.critical_penalty == 10.0

    with pytest.raises(ValueError, match="largest critical penalty"):
        ScoringConfig(critical_penalty=10.0, critical_penalty_max=9.9)
    with pytest.raises(ValueError, match="must not be negative"):
        ScoringConfig(critical_penalty=-1.0)


def test_no_penalty_means_no_limit_to_think_about() -> None:
    free = ScoringConfig(critical_penalty=0.0, critical_penalty_max=0.0)

    assert run(group("m", 4, 2), group("p", 2, 1), config=free).breakdown.critical_penalty == 0.0


def test_the_other_rules_are_as_they_were() -> None:
    # One missing skill still takes a perfect CV out of the green band; the ceiling still holds.
    assert run(group("m", 12, 11), group("p", 12, 12)).score == 79
    assert run(group("m", 4, 0), group("p", 4, 4)).score <= 20  # nothing mandatory met: the cap
    assert run(group("m", 4, 4), group("p", 4, 4)).score == 100


# === what the limit promises, over every small posting ================================

SIZES = range(1, 13)


def scores(m_total: int, p_total: int) -> list[list[int]]:
    """The score for every number of mandatory met (rows) and preferred met (columns)."""
    return [
        [run(group("m", m_total, m), group("p", p_total, p)).score for p in range(p_total + 1)]
        for m in range(m_total + 1)
    ]


def test_more_met_skills_never_lower_the_score() -> None:
    for m_total in SIZES:
        for p_total in (0, 1, 5, 12):
            table = scores(m_total, p_total)
            for m, row in enumerate(table):
                for p, value in enumerate(row):
                    if m < m_total:
                        assert table[m + 1][p] >= value, (m_total, p_total, m, p)
                    if p < p_total:
                        assert row[p + 1] >= value, (m_total, p_total, m, p)


def test_one_answer_of_the_model_never_moves_the_score_by_more_than_its_share_plus_ten() -> None:
    """One requirement judged met in one run and missing in the next.

    Two rules are left out on purpose, because they were there before and are meant: the cap of
    "no mandatory skill met" (tested below) and the ceiling of 79 that a missing skill puts on a
    score (a CV that met everything cannot stay in the green band with a skill missing).
    """
    for m_total in SIZES:
        for p_total in (0, 4, 12):
            weight = 0.8 if p_total else 1.0
            share = 100.0 * weight / m_total
            table = scores(m_total, p_total)
            for m in range(2, m_total + 1):
                for p in range(p_total + 1):
                    allowed = share + DEFAULT_CONFIG.critical_penalty + 1
                    ceiling = DEFAULT_CONFIG.critical_gap_ceiling
                    if table[m][p] > ceiling:  # the ceiling pulls a perfect CV down to 79
                        allowed = max(allowed, table[m][p] - ceiling)
                    assert table[m][p] - table[m - 1][p] <= allowed, (m_total, m, p)


def test_one_answer_of_the_model_never_moves_the_score_from_about_fifty_to_zero() -> None:
    for m_total in SIZES:
        for p_total in (0, 4, 12):
            table = scores(m_total, p_total)
            for m in range(2, m_total + 1):
                for p in range(p_total + 1):
                    if 45 <= table[m][p] <= 55:
                        assert table[m - 1][p] > 0, (m_total, p_total, m, p)


def test_the_score_is_zero_only_when_the_coverage_itself_is_thirty_or_less() -> None:
    for m_total in SIZES:
        for p_total in (0, 4, 12):
            for m in range(1, m_total + 1):  # at least one mandatory skill met
                for p in range(p_total + 1):
                    result = run(group("m", m_total, m), group("p", p_total, p))
                    if result.breakdown.skill_score >= 30.5:
                        assert result.score >= 1, (m_total, p_total, m, p)


def test_nothing_mandatory_met_is_still_capped_whatever_the_penalty() -> None:
    for p_total in (1, 4, 12):
        assert run(group("m", 5, 0), group("p", p_total, p_total)).score <= 20


def test_the_rationale_names_the_limited_penalty() -> None:
    result = run(group("m", 12, 6), group("p", 12, 7), language="en")

    assert "(-30 points)" in result.rationale and "(-60 points)" not in result.rationale
