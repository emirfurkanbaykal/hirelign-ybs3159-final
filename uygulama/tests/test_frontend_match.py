"""Reading the answer of /match/analyze: strict where the page needs a value, patient elsewhere."""

import copy
from typing import Any

import pytest

from app.schemas.match import AnalyzeResponse
from frontend.match import UnexpectedAnswer, parse_match_result
from tests.frontend_helpers import analysis_body

GAP = {"requirement": "Kubernetes", "kind": "preferred", "closest": "Docker", "similarity": 0.6}


def test_a_full_answer_is_read_into_plain_values() -> None:
    body = analysis_body(
        62, "RED", missing=["Docker"], improvable=["Kubernetes"], message="Not yet.", gaps=[GAP]
    )

    result = parse_match_result(body)

    assert result.score == 62 and result.color_code == "RED"
    assert result.user_message == "Not yet."
    assert result.missing_critical_skills == ("Docker",)
    assert result.improvable_points == ("Kubernetes",)
    assert result.optimization_allowed is False
    assert result.job == body["job"]
    assert result.rationale == "The score comes from the skills."
    breakdown = result.breakdown
    assert breakdown is not None
    assert (breakdown.mandatory_met, breakdown.mandatory_total) == (3, 4)
    assert (breakdown.preferred_met, breakdown.preferred_total) == (1, 2)
    assert breakdown.experience is not None and breakdown.experience.found_years == 4.5
    assert breakdown.gaps[0].closest == "Docker" and breakdown.gaps[0].similarity == 0.6


def test_a_gap_without_a_closest_item_and_unchecked_years_are_fine() -> None:
    body = analysis_body(gaps=[{**GAP, "closest": None}])
    body["scoring"]["breakdown"]["experience"] = {
        "required_years": None,
        "found_years": None,
        "verified": False,
        "multiplier": 1.0,
    }
    result = parse_match_result(body)
    assert result.breakdown is not None and result.breakdown.gaps[0].closest is None
    assert result.breakdown.experience is not None
    assert result.breakdown.experience.required_years is None


def mutate(path: tuple[str, ...], value: Any) -> dict[str, Any]:
    body = copy.deepcopy(analysis_body())
    node = body
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    return body


@pytest.mark.parametrize(
    "path, value",
    [
        (("scoring", "score"), 101),
        (("scoring", "score"), -1),
        (("scoring", "score"), 85.5),
        (("scoring", "score"), "85"),
        (("scoring", "score"), True),
        (("scoring", "rationale"), ""),
        (("scoring", "rationale"), None),
        (("scoring", "missing_critical_skills"), "Docker"),
        (("scoring", "missing_critical_skills"), [1]),
        (("scoring", "improvable_points"), None),
        (("decision", "color_code"), "PURPLE"),
        (("decision", "color_code"), None),
        (("decision", "user_message"), "  "),
        (("optimization_allowed",), "yes"),
        (("job",), []),
        (("job",), None),
        (("scoring",), []),
        (("decision",), None),
    ],
)
def test_an_answer_with_a_wrong_essential_is_refused(path: tuple[str, ...], value: Any) -> None:
    with pytest.raises(UnexpectedAnswer):
        parse_match_result(mutate(path, value))


@pytest.mark.parametrize("body", [None, [], "x", 3, {}])
def test_an_answer_that_is_not_an_analysis_is_refused(body: Any) -> None:
    with pytest.raises(UnexpectedAnswer):
        parse_match_result(body)


@pytest.mark.parametrize("score", [0, 100])
def test_the_ends_of_the_scale_are_scores(score: int) -> None:
    assert parse_match_result(mutate(("scoring", "score"), score)).score == score


@pytest.mark.parametrize(
    "breakdown",
    [None, "x", {}, {"mandatory_total": 1}, {"gaps": "no"}],
)
def test_a_breakdown_the_page_does_not_know_drops_only_the_explanation(breakdown: Any) -> None:
    result = parse_match_result(mutate(("scoring", "breakdown"), breakdown))
    assert result.breakdown is None
    assert result.score == 85  # the answer itself is still shown


def test_a_bad_gap_drops_the_explanation_not_the_answer() -> None:
    body = analysis_body(gaps=[{"requirement": "x"}])
    result = parse_match_result(body)
    assert result.breakdown is None and result.missing_critical_skills == ()


@pytest.mark.parametrize(("score", "color"), [(30, "RED"), (70, "YELLOW"), (90, "GREEN")])
def test_the_answers_these_tests_use_are_valid_answers_of_the_real_api(
    score: int, color: str
) -> None:
    body = analysis_body(score, color, missing=["Docker"], improvable=["Kubernetes"], gaps=[GAP])
    AnalyzeResponse.model_validate(body)  # the real response model accepts it
