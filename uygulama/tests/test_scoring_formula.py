"""Tests for the scoring formula (S2-5): deterministic arithmetic on the matches of S2-4.

The matches are built by hand, so these tests need no embeddings: they prove how the numbers become
a score, what the penalties and caps do, and what the rationale says.
"""

import ast
import itertools
import random
from pathlib import Path

import pytest

from app.core.scoring import NoScorableRequirementsError
from app.schemas.matching import RequirementMatch
from app.schemas.scoring import ScoringResult
from app.schemas.skill import Skill
from app.services.scoring import (
    DEFAULT_CONFIG,
    ExperienceEstimate,
    ScoringConfig,
    experience_multiplier,
    round_half_up,
    score_matches,
)

ROOT = Path(__file__).resolve().parent.parent
ENOUGH = ExperienceEstimate(years=10.0, verifiable=True)


def skill(name: str) -> Skill:
    return Skill(original=name, canonical=name.casefold(), resolution="unchanged")


def met(name: str) -> RequirementMatch:
    return RequirementMatch(
        requirement=skill(name),
        candidate=skill(name),
        similarity=1.0,
        status="matched",
        method="exact",
    )


def missing(name: str, closest: str | None = None, similarity: float = 0.0) -> RequirementMatch:
    if closest is None:
        return RequirementMatch(
            requirement=skill(name), similarity=0.0, status="missing", method="none"
        )
    return RequirementMatch(
        requirement=skill(name),
        candidate=skill(closest),
        similarity=similarity,
        status="missing",
        method="semantic",
    )


def group(prefix: str, total: int, found: int) -> list[RequirementMatch]:
    """``total`` requirements, the first ``found`` of which are met."""
    return [met(f"{prefix}{n}") if n < found else missing(f"{prefix}{n}") for n in range(total)]


def run(
    mandatory: list[RequirementMatch],
    preferred: list[RequirementMatch],
    *,
    years: int | None = None,
    experience: ExperienceEstimate = ENOUGH,
    config: ScoringConfig = DEFAULT_CONFIG,
    language: str = "en",
) -> ScoringResult:
    return score_matches(
        mandatory,
        preferred,
        required_years=years,
        experience=experience,
        config=config,
        language=language,  # type: ignore[arg-type]
    )


# === weights: mandatory skills count far more than preferred ones =====================


def test_all_mandatory_and_all_preferred_skills_give_the_full_score() -> None:
    assert run(group("m", 4, 4), group("p", 4, 4)).score == 100


def test_all_mandatory_skills_and_no_preferred_ones_give_eighty() -> None:
    assert run(group("m", 4, 4), group("p", 4, 0)).score == 80


def test_mandatory_skills_carry_four_times_the_weight_of_preferred_ones() -> None:
    assert DEFAULT_CONFIG.mandatory_weight == 0.8 and DEFAULT_CONFIG.preferred_weight == 0.2
    assert DEFAULT_CONFIG.mandatory_weight >= 4 * DEFAULT_CONFIG.preferred_weight - 1e-9


def test_one_more_mandatory_skill_is_worth_far_more_than_one_more_preferred_skill() -> None:
    base = run(group("m", 4, 3), group("p", 4, 2)).score  # 60
    more_mandatory = run(group("m", 4, 4), group("p", 4, 2)).score
    more_preferred = run(group("m", 4, 3), group("p", 4, 3)).score

    assert (more_mandatory - base, more_preferred - base) == (30, 5)
    assert more_mandatory - base >= 5 * (more_preferred - base)


def test_a_posting_with_only_mandatory_skills_is_scored_on_them_alone() -> None:
    assert run(group("m", 3, 3), []).score == 100
    assert run(group("m", 3, 2), []).score == 57  # 66.7 - 10


def test_a_posting_with_only_preferred_skills_is_scored_on_them_alone() -> None:
    result = run([], group("p", 4, 3))

    assert result.score == 75 and result.missing_critical_skills == []
    assert not result.breakdown.cap_applied and not result.breakdown.ceiling_applied


# === a missing mandatory skill: listed, and heavily penalized =========================


def test_a_missing_mandatory_skill_is_listed_in_the_employers_words_and_in_order() -> None:
    mandatory = [met("Python"), missing("Kubernetes"), met("Docker"), missing("K8s Operators")]

    result = run(mandatory, [])

    assert result.missing_critical_skills == ["Kubernetes", "K8s Operators"]
    assert result.improvable_points == []


def test_each_missing_critical_skill_costs_ten_points_on_top_of_its_share() -> None:
    one = run(group("m", 4, 3), group("p", 2, 2))
    two = run(group("m", 4, 2), group("p", 2, 2))

    assert one.breakdown.critical_penalty == 10.0 and two.breakdown.critical_penalty == 20.0
    assert one.breakdown.skill_score == 80.0 and one.score == 70  # 80 - 10
    assert two.breakdown.skill_score == 60.0 and two.score == 40  # 60 - 20


def test_one_missing_critical_skill_costs_much_more_than_one_missing_preferred_skill() -> None:
    perfect = run(group("m", 4, 4), group("p", 4, 4)).score
    no_preferred = run(group("m", 4, 4), group("p", 4, 3)).score
    no_critical = run(group("m", 4, 3), group("p", 4, 4)).score

    assert perfect - no_preferred == 5  # only slightly
    assert perfect - no_critical == 30  # heavily
    assert perfect - no_critical >= 5 * (perfect - no_preferred)


def test_a_missing_critical_skill_keeps_a_posting_with_many_skills_out_of_the_green_band() -> None:
    result = run(group("m", 10, 9), group("p", 2, 2))  # 92 - 10 = 82 before the ceiling

    assert result.score == 79
    assert result.breakdown.ceiling_applied and result.breakdown.raw_score == 79.0
    assert "held at 79% at most" in result.rationale


def test_the_ceiling_does_not_touch_a_score_that_is_already_lower() -> None:
    result = run(group("m", 5, 4), group("p", 2, 2))

    assert result.score == 74 and not result.breakdown.ceiling_applied


def test_no_ceiling_applies_when_nothing_is_missing() -> None:
    assert run(group("m", 10, 10), group("p", 2, 2)).score == 100


# === a missing preferred skill: an improvable point, only a slight reduction ==========


def test_a_missing_preferred_skill_is_an_improvable_point_not_a_critical_gap() -> None:
    result = run(group("m", 4, 4), [met("AWS"), missing("Kubernetes"), missing("Redis")])

    assert result.improvable_points == ["Kubernetes", "Redis"]
    assert result.missing_critical_skills == []
    assert result.breakdown.critical_penalty == 0.0


def test_missing_every_preferred_skill_still_leaves_four_fifths_of_the_score() -> None:
    assert run(group("m", 5, 5), group("p", 5, 0)).score == 80


# === strict caps ======================================================================


def test_without_any_mandatory_skill_the_score_stays_very_low() -> None:
    for preferred_total in range(1, 9):
        result = run(group("m", 4, 0), group("p", preferred_total, preferred_total))
        assert result.score <= 20


def test_the_cap_binds_when_the_weights_would_allow_more() -> None:
    generous = ScoringConfig(mandatory_weight=0.6, preferred_weight=0.4, critical_penalty=0.0)

    result = run(group("m", 2, 0), group("p", 2, 2), config=generous)

    assert result.score == 20 and result.breakdown.cap_applied
    assert result.breakdown.skill_score == 40.0 and not result.breakdown.ceiling_applied
    assert "capped at 20%" in result.rationale


def test_the_cap_is_not_reported_when_it_did_not_change_anything() -> None:
    assert not run(group("m", 4, 0), group("p", 4, 4)).breakdown.cap_applied


def test_there_is_no_cap_when_the_posting_has_no_mandatory_skills() -> None:
    assert run([], group("p", 3, 3)).score == 100


# === years of experience: a multiplier ================================================


@pytest.mark.parametrize("required", [None, 0])
def test_without_a_required_number_of_years_experience_does_not_matter(
    required: int | None,
) -> None:
    check = experience_multiplier(required, ExperienceEstimate(0.0, True), 0.45)

    assert (check.multiplier, check.verified, check.found_years) == (1.0, True, None)


@pytest.mark.parametrize(
    ("found", "multiplier"),
    [(0.0, 0.45), (1.0, 0.725), (2.0, 1.0), (3.0, 1.0), (30.0, 1.0)],
)
def test_the_multiplier_grows_with_the_years_found_up_to_the_required_number(
    found: float, multiplier: float
) -> None:
    check = experience_multiplier(2, ExperienceEstimate(found, True), 0.45)

    assert check.multiplier == pytest.approx(multiplier) and check.verified


def test_years_that_cannot_be_checked_do_not_reduce_the_score() -> None:
    check = experience_multiplier(5, ExperienceEstimate(0.0, False), 0.45)

    assert (check.multiplier, check.verified, check.found_years) == (1.0, False, None)


def test_too_little_experience_scales_the_final_score() -> None:
    result = run(
        group("m", 4, 4), group("p", 2, 2), years=7, experience=ExperienceEstimate(23 / 12, True)
    )

    assert result.score == 60 and result.breakdown.experience.multiplier == pytest.approx(
        0.6006, abs=1e-4
    )
    assert result.missing_critical_skills == []  # experience is not a skill


def test_the_score_is_rounded_half_up() -> None:
    result = run(group("m", 3, 3), [], years=2, experience=ExperienceEstimate(1.0, True))

    assert result.breakdown.raw_score == 72.5 and result.score == 73  # Python's round() gives 72


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0.0, 0),
        (0.49, 0),
        (0.5, 1),
        (1.5, 2),
        (2.5, 3),
        (74.49, 74),
        (74.5, 75),
        (99.5, 100),
        (100.0, 100),
    ],
)
def test_round_half_up(value: float, expected: int) -> None:
    assert round_half_up(value) == expected


def test_a_floor_of_one_switches_the_experience_check_off() -> None:
    config = ScoringConfig(experience_floor=1.0)

    assert (
        run(
            group("m", 2, 2), [], years=9, experience=ExperienceEstimate(0.0, True), config=config
        ).score
        == 100
    )


# === the score is a whole number from 0 to 100, always ================================


def test_every_combination_gives_a_whole_number_from_zero_to_one_hundred() -> None:
    for total_m, total_p in itertools.product(range(0, 7), repeat=2):
        if total_m == total_p == 0:
            continue
        for found_m, found_p in itertools.product(range(total_m + 1), range(total_p + 1)):
            for years, found in ((None, 0.0), (3, 0.0), (3, 1.4), (3, 9.0)):
                result = run(
                    group("m", total_m, found_m),
                    group("p", total_p, found_p),
                    years=years,
                    experience=ExperienceEstimate(found, True),
                )
                assert isinstance(result.score, int) and 0 <= result.score <= 100
                assert 0.0 <= result.breakdown.raw_score <= 100.0


def _score_of(
    total_m: int,
    total_p: int,
    found_m: int,
    found_p: int,
    years: int | None,
    experience: ExperienceEstimate,
) -> int:
    return run(
        group("m", total_m, found_m),
        group("p", total_p, found_p),
        years=years,
        experience=experience,
    ).score


def test_a_better_cv_never_scores_lower() -> None:
    generator = random.Random(7)
    for _ in range(300):
        total_m, total_p = generator.randint(1, 8), generator.randint(0, 8)
        found_m, found_p = generator.randint(0, total_m), generator.randint(0, total_p)
        years, found = generator.choice([None, 2, 5]), generator.random() * 8
        experience = ExperienceEstimate(found, True)

        base = _score_of(total_m, total_p, found_m, found_p, years, experience)
        if found_m < total_m:
            assert _score_of(total_m, total_p, found_m + 1, found_p, years, experience) >= base
        if found_p < total_p:
            assert _score_of(total_m, total_p, found_m, found_p + 1, years, experience) >= base
        more_years = ExperienceEstimate(found + 1.0, True)
        assert _score_of(total_m, total_p, found_m, found_p, years, more_years) >= base


def test_the_same_input_always_gives_the_same_result() -> None:
    mandatory, preferred = group("m", 5, 3), group("p", 3, 1)
    experience = ExperienceEstimate(2.5, True)

    results = [run(mandatory, preferred, years=4, experience=experience) for _ in range(50)]

    assert all(result == results[0] for result in results)


# === nothing to score =================================================================


def test_a_posting_without_mandatory_and_preferred_skills_cannot_be_scored() -> None:
    with pytest.raises(NoScorableRequirementsError) as error:
        run([], [])

    assert (error.value.code, error.value.http_status) == ("scoring_no_requirements", 422)


# === the breakdown explains the score =================================================


def test_the_breakdown_reproduces_the_score() -> None:
    result = run(
        group("m", 5, 4), group("p", 3, 1), years=6, experience=ExperienceEstimate(3.0, True)
    )
    breakdown = result.breakdown

    expected = (
        max(0.0, breakdown.skill_score - breakdown.critical_penalty)
        * breakdown.experience.multiplier
    )
    assert breakdown.raw_score == pytest.approx(expected, abs=1e-3)
    assert result.score == round_half_up(breakdown.raw_score)
    assert (breakdown.mandatory_met, breakdown.mandatory_total) == (4, 5)
    assert (breakdown.preferred_met, breakdown.preferred_total) == (1, 3)


def test_gaps_name_the_closest_cv_item_and_how_close_it_is() -> None:
    result = run(
        [met("Python"), missing("Kubernetes", "Docker", 0.62), missing("Terraform")],
        [missing("AWS", "Azure", 0.71)],
    )

    gaps = [
        (gap.kind, gap.requirement, gap.closest, gap.similarity) for gap in result.breakdown.gaps
    ]
    assert gaps == [
        ("mandatory", "Kubernetes", "Docker", 0.62),
        ("mandatory", "Terraform", None, 0.0),
        ("preferred", "AWS", "Azure", 0.71),
    ]


# === configuration ====================================================================


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"mandatory_weight": 0.5, "preferred_weight": 0.5}, "larger than the preferred"),
        ({"mandatory_weight": 0.3, "preferred_weight": 0.7}, "larger than the preferred"),
        ({"mandatory_weight": 0.8, "preferred_weight": 0.0}, "larger than the preferred"),
        ({"mandatory_weight": 0.8, "preferred_weight": 0.3}, "add up to 1"),
        ({"critical_penalty": -1.0}, "must not be negative"),
        ({"no_mandatory_cap": 101.0}, "cap must be between"),
        ({"no_mandatory_cap": -1.0}, "cap must be between"),
        ({"critical_gap_ceiling": 120.0}, "ceiling must be between"),
        ({"experience_floor": 1.5}, "floor must be between"),
        ({"experience_floor": -0.1}, "floor must be between"),
    ],
)
def test_invalid_configurations_are_rejected(changes: dict[str, float], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        ScoringConfig(**changes)


def test_the_defaults_are_the_documented_numbers() -> None:
    assert ScoringConfig(0.8, 0.2, 10.0, 20.0, 79.0, 0.45) == DEFAULT_CONFIG


def test_a_different_configuration_changes_the_score() -> None:
    harsher = ScoringConfig(critical_penalty=20.0)

    assert run(group("m", 5, 4), group("p", 2, 2), config=harsher).score == 64
    assert run(group("m", 5, 4), group("p", 2, 2)).score == 74


# === the rationale ====================================================================


def test_the_rationale_explains_the_score_in_english() -> None:
    result = run(
        [*group("m", 4, 4), missing("Kubernetes")],
        group("p", 2, 2),
        years=3,
        experience=ExperienceEstimate(5.3, True),
    )

    assert result.rationale == (
        "Score is 74% because 4 of 5 mandatory skills are met; missing critical skill: "
        "Kubernetes (-10 points); 2 of 2 preferred skills are met; "
        "the 3-year experience requirement is met."
    )


def test_the_rationale_explains_the_score_in_turkish() -> None:
    result = run(
        [*group("m", 4, 4), missing("Kubernetes")],
        group("p", 2, 2),
        years=3,
        experience=ExperienceEstimate(5.3, True),
        language="tr",
    )

    assert result.rationale == (
        "Skor %74: 4/5 zorunlu beceri karşılanıyor; eksik kritik beceri: Kubernetes (-10 puan); "
        "2/2 tercih edilen beceri karşılanıyor; 3 yıllık deneyim koşulu karşılanıyor."
    )


def test_the_rationale_names_the_missing_preferred_skills() -> None:
    english = run(group("m", 2, 2), [met("AWS"), missing("Redis")])
    turkish = run(group("m", 2, 2), [met("AWS"), missing("Redis")], language="tr")

    assert "1 of 2 preferred skills are met (missing: Redis)" in english.rationale
    assert "1/2 tercih edilen beceri karşılanıyor (eksik: Redis)" in turkish.rationale


def test_the_rationale_says_when_all_or_none_of_the_mandatory_skills_are_met() -> None:
    assert "all 3 mandatory skills are met" in run(group("m", 3, 3), []).rationale
    none = run(group("m", 3, 0), [])
    assert "none of the 3 mandatory skills is met" in none.rationale
    assert (
        "hiçbir zorunlu beceri karşılanmıyor (0/3)"
        in run(group("m", 3, 0), [], language="tr").rationale
    )


def test_a_long_list_of_missing_skills_is_shortened() -> None:
    result = run([missing(f"Skill {n}") for n in range(8)], [])

    assert "Skill 0, Skill 1, Skill 2, Skill 3, Skill 4 and 3 more" in result.rationale
    assert "Skill 5" not in result.rationale
    assert (
        "ve 3 tane daha" in run([missing(f"S{n}") for n in range(8)], [], language="tr").rationale
    )


def test_the_rationale_explains_a_shortage_of_experience() -> None:
    experience = ExperienceEstimate(23 / 12, True)

    english = run(group("m", 2, 2), [], years=7, experience=experience)
    turkish = run(group("m", 2, 2), [], years=7, experience=experience, language="tr")

    assert (
        "experience is 1.9 years against 7 required, which scales the score to 60%"
        in english.rationale
    )
    assert "deneyim 1,9 yıl, aranan 7 yıl; skor %60 ile çarpıldı" in turkish.rationale


def test_the_rationale_says_when_experience_could_not_be_checked() -> None:
    unreadable = ExperienceEstimate(0.0, False)

    english = run(group("m", 2, 2), [], years=3, experience=unreadable)
    turkish = run(group("m", 2, 2), [], years=3, experience=unreadable, language="tr")

    assert (
        "experience could not be checked because the CV has no readable job dates"
        in english.rationale
    )
    assert "deneyim doğrulanamadı" in turkish.rationale and english.score == 100


def test_the_rationale_mentions_the_ceiling_and_the_cap() -> None:
    generous = ScoringConfig(mandatory_weight=0.6, preferred_weight=0.4, critical_penalty=0.0)
    capped = run(group("m", 2, 0), group("p", 2, 2), config=generous)
    ceiling = run(group("m", 10, 9), group("p", 2, 2), language="tr")

    assert "no mandatory skill is met, so the score is capped at 20%" in capped.rationale
    assert "eksik kritik beceri olduğu için skor en fazla %79 olabilir" in ceiling.rationale
    assert "held at" not in capped.rationale  # the cap explains it; the ceiling is not repeated


def test_the_rationale_never_mentions_what_the_posting_does_not_ask() -> None:
    result = run(group("m", 2, 2), [])

    assert "preferred" not in result.rationale and "experience" not in result.rationale


def test_the_rationale_is_short() -> None:
    result = run(
        [missing(f"Mandatory skill number {n}") for n in range(30)],
        [missing(f"Preferred skill number {n}") for n in range(30)],
        years=9,
        experience=ExperienceEstimate(1.0, True),
    )

    assert len(result.rationale) < 500


# === transparency: arithmetic only, no model ==========================================

FORBIDDEN = {
    "openai",
    "httpx",
    "httpx2",
    "requests",
    "random",
    "time",
    "datetime",
    "asyncio",
    "socket",
    "pathlib",
    "os",
}
FORBIDDEN_APP = (
    "app.core.llm",
    "app.services.llm",
    "app.services.embeddings",
    "app.services.job_posting",
)


def test_the_formula_module_is_plain_synchronous_arithmetic() -> None:
    tree = ast.parse((ROOT / "app" / "services" / "scoring" / "formula.py").read_text("utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            imported.add(node.module)
        assert not isinstance(node, ast.AsyncFunctionDef | ast.Await), "the formula must not do I/O"

    assert not {name.split(".")[0] for name in imported} & FORBIDDEN
    assert not [name for name in imported if name.startswith(FORBIDDEN_APP)]
