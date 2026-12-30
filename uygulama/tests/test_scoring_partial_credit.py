"""Partial credit (S6-3): a similar skill under the threshold earns part of a requirement.

The matches are built by hand, like in the formula tests: no embeddings, no model.
"""

import pytest

from app.schemas.matching import RequirementMatch
from app.services.scoring import DEFAULT_CONFIG, ScoringConfig, score_matches
from app.services.scoring.experience import ExperienceEstimate
from app.services.scoring.formula import requirement_credit
from tests.test_scoring_formula import ENOUGH, group, met, missing, skill

# floor 0.65, threshold 0.85, max 0.5: a similarity of 0.75 is halfway, so it earns 0.25.
CONFIG = ScoringConfig()


def near(name: str, similarity: float) -> RequirementMatch:
    return missing(name, "closest", similarity)


def score(mandatory: list[RequirementMatch], preferred: list[RequirementMatch] | None = None, **kw):  # type: ignore[no-untyped-def]
    return score_matches(
        mandatory, preferred or [], required_years=None, experience=ENOUGH, config=CONFIG, **kw
    )


# === the credit of one requirement ====================================================


def test_a_met_requirement_is_worth_one() -> None:
    assert requirement_credit(met("python"), CONFIG) == 1.0


@pytest.mark.parametrize("similarity", [0.0, 0.3, 0.64, 0.6499, 0.65])
def test_a_requirement_at_or_under_the_floor_earns_nothing(similarity: float) -> None:
    assert requirement_credit(near("x", similarity), CONFIG) == 0.0


def test_the_credit_grows_linearly_between_the_floor_and_the_threshold() -> None:
    assert requirement_credit(near("x", 0.75), CONFIG) == pytest.approx(0.25)
    assert requirement_credit(near("x", 0.80), CONFIG) == pytest.approx(0.375)
    assert requirement_credit(near("x", 0.70), CONFIG) == pytest.approx(0.125)


def test_the_credit_just_under_the_threshold_stays_under_the_maximum() -> None:
    credit = requirement_credit(near("x", 0.8499), CONFIG)
    assert 0.49 < credit < 0.5


def test_the_credit_is_zero_when_partial_credit_is_switched_off() -> None:
    off = ScoringConfig(partial_credit_max=0.0)
    assert requirement_credit(near("x", 0.84), off) == 0.0


def test_the_credit_never_exceeds_the_maximum_even_above_the_threshold() -> None:
    # The matcher may have used a stricter threshold than the formula's: 0.95 is still "missing".
    assert requirement_credit(near("x", 0.95), CONFIG) == 0.5


def test_a_floor_equal_to_the_threshold_with_credit_off_does_not_divide_by_zero() -> None:
    off = ScoringConfig(match_threshold=0.65, partial_credit_floor=0.65, partial_credit_max=0.0)
    assert requirement_credit(near("x", 0.7), off) == 0.0


def test_a_match_with_no_candidate_earns_nothing() -> None:
    assert requirement_credit(missing("x"), CONFIG) == 0.0


# === the score ========================================================================


def test_a_near_miss_scores_between_a_miss_and_a_match() -> None:
    plain = score([met("a"), met("b"), missing("c", "closest", 0.5)])
    close = score([met("a"), met("b"), near("c", 0.80)])
    full = score([met("a"), met("b"), met("c")])

    assert plain.score < close.score < full.score


def test_the_numbers_of_one_near_miss_are_exact() -> None:
    # credit 0.375: coverage (2 + 0.375) / 3 = 79.1667, penalty 10 * (1 - 0.375) = 6.25.
    result = score([met("a"), met("b"), near("c", 0.80)])

    assert result.breakdown.skill_score == pytest.approx(79.1667, abs=1e-4)
    assert result.breakdown.critical_penalty == pytest.approx(6.25)
    assert result.breakdown.partial_credit == pytest.approx(0.375)
    assert result.score == 73  # 79.1667 - 6.25 = 72.9167


def test_a_near_miss_is_still_missing_and_still_listed_as_a_gap() -> None:
    result = score([met("a"), near("c", 0.80)])

    assert result.missing_critical_skills == ["c"]
    assert result.breakdown.mandatory_met == 1
    assert [gap.requirement for gap in result.breakdown.gaps] == ["c"]
    assert result.breakdown.gaps[0].similarity == 0.80


def test_a_near_miss_never_lifts_the_score_above_the_ceiling() -> None:
    result = score(group("m", 9, 9)[:-1] + [near("last", 0.849)])

    assert result.breakdown.ceiling_applied
    assert result.score <= int(DEFAULT_CONFIG.critical_gap_ceiling)


def test_near_misses_do_not_lift_the_cap_when_no_mandatory_skill_is_met() -> None:
    result = score([near("a", 0.84), near("b", 0.84)], group("p", 4, 4))

    assert result.breakdown.cap_applied and result.score == 20


def test_a_near_miss_of_a_preferred_skill_adds_to_the_preferred_share() -> None:
    plain = score([met("a")], [met("p"), missing("q", "closest", 0.5)])
    close = score([met("a")], [met("p"), near("q", 0.80)])

    assert close.score > plain.score
    assert close.breakdown.partial_credit == pytest.approx(0.375)
    assert close.breakdown.critical_penalty == 0.0  # a preferred skill never costs the penalty


def test_a_posting_with_only_a_near_missed_requirement_gets_a_graded_score() -> None:
    result = score([], [near("p", 0.80)])  # only preferred skills: the share is the whole score

    assert result.score == 38  # 37.5 rounds half up


def test_without_near_misses_the_score_is_what_it_was_before() -> None:
    off = ScoringConfig(partial_credit_max=0.0)
    matches = [met("a"), missing("b", "x", 0.84), missing("c")]
    with_credit = score(matches)
    without = score_matches(matches, [], required_years=None, experience=ENOUGH, config=off)

    assert with_credit.score > without.score
    assert without.breakdown.partial_credit == 0.0
    assert without.score == 13  # 33.33 - 2 * 10


def test_the_experience_multiplier_still_applies_to_the_credit() -> None:
    result = score_matches(
        [met("a"), near("b", 0.80)],
        [],
        required_years=4,
        experience=ExperienceEstimate(years=2.0, verifiable=True),
        config=CONFIG,
    )

    # coverage 68.75, penalty 6.25 -> 62.5, times 0.45 + 0.55 * 0.5 = 0.725
    assert result.score == 45


def test_the_rationale_mentions_partial_credit_only_when_it_was_given() -> None:
    with_credit = score([met("a"), near("b", 0.80)])
    without = score([met("a"), missing("b", "x", 0.5)])

    assert "partial credit" not in without.rationale
    assert "partial credit" in score([met("a"), near("b", 0.80)], language="en").rationale
    assert "kısmi puan" in with_credit.rationale


def test_the_rationale_counts_requirements_met_by_the_judge() -> None:
    judged = RequirementMatch(
        requirement=skill("broad"),
        candidate=skill("cnn"),
        similarity=0.3,
        status="matched",
        method="judge",
    )
    result = score([met("a"), judged], language="en")

    assert result.breakdown.judge_matched == 1 and result.breakdown.mandatory_met == 2
    assert "1 requirement was matched because a more specific skill" in result.rationale
    assert score([met("a"), met("b")]).breakdown.judge_matched == 0


# === the configuration ================================================================


def test_the_floor_must_be_under_the_threshold_when_partial_credit_is_on() -> None:
    with pytest.raises(ValueError, match="floor"):
        ScoringConfig(match_threshold=0.6, partial_credit_floor=0.65)
    with pytest.raises(ValueError, match="floor"):
        ScoringConfig(match_threshold=0.65, partial_credit_floor=0.65)
    ScoringConfig(match_threshold=0.6, partial_credit_floor=0.65, partial_credit_max=0.0)


@pytest.mark.parametrize("value", [-0.1, 1.0, 1.5])
def test_the_maximum_credit_is_at_least_zero_and_under_one(value: float) -> None:
    with pytest.raises(ValueError, match="partial credit"):
        ScoringConfig(partial_credit_max=value)


@pytest.mark.parametrize("value", [-0.1, 1.1])
def test_the_threshold_is_a_similarity(value: float) -> None:
    with pytest.raises(ValueError, match="threshold"):
        ScoringConfig(match_threshold=value)
