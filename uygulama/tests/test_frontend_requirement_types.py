"""S8-2, the page: only skills can be confirmed as skills; other requirements are information."""

import copy
from typing import Any

import httpx2

from frontend import flow
from frontend.match import parse_match_result
from tests.frontend_helpers import FakeBackend, analysis_body
from tests.test_frontend_app import texts
from tests.test_frontend_attested import CV_WITH_SKILLS, JOB, LABEL
from tests.test_frontend_results_app import go

GAPS: list[dict[str, Any]] = [
    {"requirement": "Kubernetes", "kind": "mandatory", "closest": None, "similarity": 0.1},
    {
        "requirement": "German (B2)",
        "kind": "mandatory",
        "closest": "Almanca (B1)",
        "similarity": 0.0,
        "type": "language",
    },
]


def state_with(gaps: list[dict[str, Any]], other: Any = None) -> flow.State:
    body = analysis_body(40, "YELLOW", missing=["Kubernetes", "German (B2)"], gaps=gaps)
    if other is not None:
        body["job"]["other_requirements"] = other
    state: flow.State = {}
    flow.init_state(state)
    state[flow.PARSED_CV] = copy.deepcopy(CV_WITH_SKILLS)
    state[flow.MATCH_RESULTS] = parse_match_result(body)
    return state


def test_a_language_gap_is_not_offered_as_a_skill() -> None:
    offered = flow.missing_skills(state_with(copy.deepcopy(GAPS)))

    assert [g.requirement for g in offered] == ["Kubernetes"]


def test_the_type_of_a_gap_is_read_and_defaults_to_skill() -> None:
    result = parse_match_result(
        analysis_body(40, "YELLOW", missing=["Kubernetes"], gaps=copy.deepcopy(GAPS))
    )

    assert result.breakdown is not None
    assert [g.type for g in result.breakdown.gaps] == ["skill", "language"]


def test_an_unknown_type_is_a_skill() -> None:
    gaps = copy.deepcopy(GAPS)
    gaps[1]["type"] = "something else"

    result = parse_match_result(analysis_body(40, "YELLOW", missing=["x"], gaps=gaps))

    assert result.breakdown is not None and result.breakdown.gaps[1].type == "skill"


def test_the_other_requirements_are_listed_once_as_lines() -> None:
    state = state_with(
        copy.deepcopy(GAPS), ["Bachelor's degree", "Bachelor's degree", "Kaggle\nportfolio", 5, ""]
    )

    assert flow.other_requirements(state) == ("Bachelor's degree", "Kaggle portfolio")


def test_without_other_requirements_nothing_is_listed() -> None:
    assert flow.other_requirements(state_with(copy.deepcopy(GAPS))) == ()
    assert flow.other_requirements({}) == ()
    assert flow.other_requirements(state_with(copy.deepcopy(GAPS), "not a list")) == ()


def test_confirming_cannot_add_a_language_or_an_other_requirement_as_a_skill() -> None:
    state = state_with(copy.deepcopy(GAPS), ["Bachelor's degree"])

    added = flow.confirm_skills(state, ["German (B2)", "Bachelor's degree", "Kubernetes"])

    assert added == 1
    cv = flow.parsed_cv(state)
    assert cv is not None and cv["skills"]["technical_skills"][-1] == "Kubernetes"
    assert "German (B2)" not in cv["skills"]["technical_skills"]


# === the page ==========================================================================


def test_the_page_lists_other_requirements_without_a_box(monkeypatch: Any) -> None:
    body = analysis_body(40, "YELLOW", missing=["Kubernetes"], gaps=copy.deepcopy(GAPS[:1]))
    body["job"]["other_requirements"] = ["Bachelor's degree"]
    backend = FakeBackend()
    backend.analyze_answer = lambda: httpx2.Response(200, json=body)

    at, _ = go(monkeypatch, backend, cv=copy.deepcopy(CV_WITH_SKILLS))

    assert [h.value for h in at.tabs[JOB].subheader if "not scored" in h.value]
    assert "Bachelor's degree" in " ".join(texts(at.tabs[JOB].markdown)).replace("\\", "")
    boxes = [c for c in at.tabs[JOB].checkbox if c.label == LABEL]
    assert len(boxes) == 1  # Kubernetes only: the degree has no box
