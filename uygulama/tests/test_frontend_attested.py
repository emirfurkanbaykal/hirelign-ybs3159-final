"""S7-6, the page: skills the posting asks for that the CV lacks, confirmed one by one.

Nothing is added unless the person ticks the box and presses the button. A confirmed skill goes
into the skills list, marked ``user_attested``; the job is analyzed again with it. All data is
fictional.
"""

import copy
from typing import Any, cast

import httpx2
import pytest

from frontend import cv_edit, flow
from frontend.client import BackendError
from frontend.cv_edit import build_cv, confirmed_still_listed, draft_from_cv
from frontend.match import Gap, parse_match_result
from frontend.optimize import compare_cvs
from tests.frontend_helpers import CV, FakeBackend, analysis_body, optimize_body
from tests.test_frontend_app import button, texts
from tests.test_frontend_editor_app import REVIEW
from tests.test_frontend_results_app import RESULTS, go, optimized_of

JOB = 2  # the position of the Job match tab
LABEL = "I have this skill"
GAPS: list[dict[str, Any]] = [
    {"requirement": "Kubernetes", "kind": "mandatory", "closest": "Docker", "similarity": 0.4},
    {"requirement": "Terraform", "kind": "preferred", "closest": None, "similarity": 0.1},
]
CV_WITH_SKILLS: dict[str, Any] = {
    **CV,
    "skills": {"technical_skills": ["Python", "FastAPI"], "soft_skills": ["Teamwork"]},
    "work_experience": [
        {"company": "Acme", "job_title": "Developer", "bullet_points": ["Built APIs"]}
    ],
}


def state_with(
    analysis: dict[str, Any] | None = None, cv: dict[str, Any] | None = None
) -> flow.State:
    state: flow.State = {}
    flow.init_state(state)
    state[flow.PARSED_CV] = copy.deepcopy(CV_WITH_SKILLS if cv is None else cv)
    body = analysis or analysis_body(40, "YELLOW", missing=["Kubernetes"], improvable=["Terraform"])
    state[flow.MATCH_RESULTS] = parse_match_result(body)
    return state


def with_gaps() -> flow.State:
    return state_with(
        analysis_body(
            40, "YELLOW", missing=["Kubernetes"], improvable=["Terraform"], gaps=copy.deepcopy(GAPS)
        )
    )


# === what is offered ==================================================================


def test_the_missing_skills_come_from_the_gaps_required_first() -> None:
    gaps = copy.deepcopy(GAPS)
    gaps.reverse()  # preferred first in the answer
    state = state_with(analysis_body(40, "YELLOW", missing=["Kubernetes"], gaps=gaps))

    offered = flow.missing_skills(state)

    assert [g.requirement for g in offered] == ["Kubernetes", "Terraform"]
    assert [g.kind for g in offered] == ["mandatory", "preferred"]
    assert offered[0].closest == "Docker"


def test_without_a_breakdown_the_two_lists_are_used() -> None:
    body = analysis_body(40, "YELLOW", missing=["Kubernetes"], improvable=["Terraform"])
    del body["scoring"]["breakdown"]

    offered = flow.missing_skills(state_with(body))

    assert [(g.requirement, g.kind) for g in offered] == [
        ("Kubernetes", "mandatory"),
        ("Terraform", "preferred"),
    ]


def test_nothing_is_offered_before_an_analysis_or_without_a_cv() -> None:
    state = state_with()
    state[flow.MATCH_RESULTS] = None
    assert flow.missing_skills(state) == ()

    state = with_gaps()
    state[flow.PARSED_CV] = None
    assert flow.missing_skills(state) == ()


def test_a_skill_the_cv_already_lists_is_not_offered() -> None:
    state = with_gaps()
    state[flow.PARSED_CV]["skills"]["technical_skills"].append("kubernetes")

    assert [g.requirement for g in flow.missing_skills(state)] == ["Terraform"]


def test_a_skill_is_offered_once_and_a_blank_or_too_long_one_never() -> None:
    gaps = [
        {"requirement": "Go", "kind": "mandatory", "closest": None, "similarity": 0.0},
        {"requirement": " go ", "kind": "preferred", "closest": None, "similarity": 0.0},
        {"requirement": "x" * (cv_edit.MAX_SKILL_CHARS + 1), "kind": "preferred",
         "closest": None, "similarity": 0.0},
        {"requirement": "y" * cv_edit.MAX_SKILL_CHARS, "kind": "preferred",
         "closest": None, "similarity": 0.0},
    ]  # fmt: skip
    state = state_with(analysis_body(40, "YELLOW", missing=["Go"], gaps=gaps))

    assert [g.requirement for g in flow.missing_skills(state)] == ["Go", "y" * 100]


def test_a_long_skill_is_written_on_one_line() -> None:
    gaps = [{"requirement": "Machine\n  Learning", "kind": "mandatory", "closest": None,
             "similarity": 0.0}]  # fmt: skip
    state = state_with(analysis_body(40, "YELLOW", missing=["x"], gaps=gaps))

    assert flow.missing_skills(state)[0].requirement == "Machine Learning"


# === confirming =======================================================================


def test_a_ticked_skill_is_added_to_the_list_and_marked() -> None:
    state = with_gaps()

    added = flow.confirm_skills(state, ["Kubernetes"])

    skills = state[flow.PARSED_CV]["skills"]
    assert added == 1
    assert skills["technical_skills"] == ["Python", "FastAPI", "Kubernetes"]
    assert skills["user_attested"] == ["Kubernetes"]
    assert skills["soft_skills"] == ["Teamwork"]  # the rest of the skills is untouched
    assert flow.confirmed_skills(state[flow.PARSED_CV]) == ("Kubernetes",)


def test_an_unticked_skill_is_never_added() -> None:
    state = with_gaps()

    flow.confirm_skills(state, ["Kubernetes"])

    assert "Terraform" not in state[flow.PARSED_CV]["skills"]["technical_skills"]
    assert "Terraform" not in state[flow.PARSED_CV]["skills"]["user_attested"]


def test_nothing_ticked_changes_nothing() -> None:
    state = with_gaps()
    before = copy.deepcopy(state[flow.PARSED_CV])
    generation = flow.edit_generation(state)

    assert flow.confirm_skills(state, []) == 0

    assert state[flow.PARSED_CV] == before and flow.edit_generation(state) == generation


@pytest.mark.parametrize("name", ["Rust", "", "  ", "kubernetes?", "Python"])
def test_only_an_offered_skill_can_be_confirmed(name: str) -> None:
    state = with_gaps()
    before = copy.deepcopy(state[flow.PARSED_CV])

    assert flow.confirm_skills(state, [name]) == 0

    assert state[flow.PARSED_CV] == before


def test_the_names_are_matched_without_case_or_extra_spaces_and_added_as_offered() -> None:
    state = with_gaps()

    flow.confirm_skills(state, ["  KUBERNETES  "])

    assert state[flow.PARSED_CV]["skills"]["user_attested"] == ["Kubernetes"]


def test_a_skill_ticked_twice_is_added_once() -> None:
    state = with_gaps()

    assert flow.confirm_skills(state, ["Kubernetes", "kubernetes", "Terraform"]) == 2

    assert state[flow.PARSED_CV]["skills"]["user_attested"] == ["Kubernetes", "Terraform"]


def test_earlier_confirmations_are_kept() -> None:
    state = with_gaps()
    flow.confirm_skills(state, ["Kubernetes"])
    state[flow.MATCH_RESULTS] = parse_match_result(
        analysis_body(40, "YELLOW", missing=["Terraform"], gaps=copy.deepcopy(GAPS[1:]))
    )

    flow.confirm_skills(state, ["Terraform"])

    assert flow.confirmed_skills(state[flow.PARSED_CV]) == ("Kubernetes", "Terraform")


def test_the_cv_that_was_there_is_not_changed_in_place() -> None:
    state = with_gaps()
    before = state[flow.PARSED_CV]
    snapshot = copy.deepcopy(before)

    flow.confirm_skills(state, ["Kubernetes"])

    assert before == snapshot and state[flow.PARSED_CV] is not before


def test_the_form_starts_again_from_the_new_cv() -> None:
    state = with_gaps()
    generation = flow.edit_generation(state)

    flow.confirm_skills(state, ["Kubernetes"])

    assert flow.edit_generation(state) == generation + 1


def test_a_cv_without_a_skills_block_gets_one() -> None:
    state = with_gaps()
    del state[flow.PARSED_CV]["skills"]

    flow.confirm_skills(state, ["Kubernetes"])

    assert state[flow.PARSED_CV]["skills"] == {
        "technical_skills": ["Kubernetes"],
        "user_attested": ["Kubernetes"],
    }


def test_the_skill_list_has_a_limit() -> None:
    state = with_gaps()
    state[flow.PARSED_CV]["skills"]["technical_skills"] = [f"S{n}" for n in range(99)]

    assert flow.confirm_skills(state, ["Kubernetes", "Terraform"]) == 1
    assert flow.confirm_skills(state, ["Terraform"]) == 0


def test_without_a_cv_nothing_can_be_confirmed() -> None:
    state = with_gaps()
    state[flow.PARSED_CV] = None

    with pytest.raises(BackendError):
        flow.confirm_skills(state, ["Kubernetes"])


@pytest.mark.parametrize("cv", [None, {}, {"skills": None}, {"skills": {"user_attested": "x"}}])
def test_confirmed_skills_reads_odd_cvs_as_empty(cv: dict[str, Any] | None) -> None:
    assert flow.confirmed_skills(cv) == ()


# === the review form keeps the confirmation ===========================================


def confirmed_cv() -> dict[str, Any]:
    cv = copy.deepcopy(CV_WITH_SKILLS)
    cv["skills"]["technical_skills"] += ["Kubernetes", "Terraform"]
    cv["skills"]["user_attested"] = ["Kubernetes", "Terraform"]
    return cv


def built(draft: dict[str, Any]) -> dict[str, Any]:
    result = build_cv(draft)
    assert result.cv is not None, result.errors
    return result.cv


def test_an_unchanged_form_gives_the_same_cv_back() -> None:
    cv = confirmed_cv()

    assert built(draft_from_cv(cv))["skills"]["user_attested"] == ["Kubernetes", "Terraform"]


def test_a_cv_that_never_had_confirmations_does_not_gain_the_key() -> None:
    assert "user_attested" not in built(draft_from_cv(copy.deepcopy(CV_WITH_SKILLS)))["skills"]


def test_an_empty_list_that_was_there_stays_there() -> None:
    cv = copy.deepcopy(CV_WITH_SKILLS)
    cv["skills"]["user_attested"] = []

    assert built(draft_from_cv(cv))["skills"]["user_attested"] == []


def test_taking_a_skill_out_of_the_list_takes_its_confirmation_out() -> None:
    draft = draft_from_cv(confirmed_cv())
    draft["skills"]["technical_skills"] = [
        s for s in draft["skills"]["technical_skills"] if s != "Kubernetes"
    ]

    assert built(draft)["skills"]["user_attested"] == ["Terraform"]


def test_the_form_never_confirms_a_skill_by_itself() -> None:
    draft = draft_from_cv(copy.deepcopy(CV_WITH_SKILLS))
    draft["skills"]["technical_skills"].append("Kubernetes")  # typed in the table: not confirmed

    skills = built(draft)["skills"]

    assert "Kubernetes" in skills["technical_skills"] and "user_attested" not in skills


def test_a_damaged_memory_of_the_confirmations_is_survived() -> None:
    draft = draft_from_cv(confirmed_cv())
    draft[cv_edit.EXTRA]["attested"] = [None, 3, {"a": 1}, "Kubernetes"]

    assert built(draft)["skills"]["user_attested"] == ["Kubernetes"]


@pytest.mark.parametrize(
    ("confirmed", "listed", "kept"),
    [
        (["Go"], ["Go", "Python"], ["Go"]),
        (["go"], ["Go"], ["go"]),
        (["Go", "GO", "go"], ["Go"], ["Go"]),
        (["Go", "Rust"], ["Go"], ["Go"]),
        ([], ["Go"], []),
        (["Go"], [], []),
    ],
)
def test_confirmed_still_listed(confirmed: list[str], listed: list[str], kept: list[str]) -> None:
    assert confirmed_still_listed(confirmed, listed) == kept


# === the comparison names them ========================================================


def test_the_comparison_says_which_skills_the_person_confirmed() -> None:
    cv = confirmed_cv()
    changed = copy.deepcopy(cv)
    changed["skills"]["technical_skills"].append("Docker")

    lines = compare_cvs(cv, changed).skills_after

    assert lines == (
        "Technical skills: Python, FastAPI, Kubernetes (confirmed by you), "
        "Terraform (confirmed by you), Docker",
        "Soft skills: Teamwork",
    )


# === the page =========================================================================


def analysis_with_gaps(*, missing: list[str] | None = None) -> FakeBackend:
    backend = FakeBackend()
    body = analysis_body(
        40, "YELLOW", missing=["Kubernetes"], improvable=["Terraform"], gaps=copy.deepcopy(GAPS)
    )
    backend.analyze_answer = lambda: httpx2.Response(200, json=body)
    return backend


def page(monkeypatch: pytest.MonkeyPatch) -> tuple[Any, FakeBackend]:
    backend = analysis_with_gaps()
    return go(monkeypatch, backend, cv=copy.deepcopy(CV_WITH_SKILLS))


def boxes(at: Any) -> list[Any]:
    return [c for c in at.tabs[JOB].checkbox if c.label == LABEL]


def cv_of(at: Any) -> dict[str, Any]:
    return cast(dict[str, Any], at.session_state[flow.PARSED_CV])


def test_each_missing_skill_has_a_box_and_all_start_unticked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = page(monkeypatch)

    assert [h.value for h in at.tabs[JOB].subheader if "not in your CV" in h.value]
    assert len(boxes(at)) == 2 and not any(b.value for b in boxes(at))
    shown = " ".join(texts(at.tabs[JOB].markdown)).replace("\\", "").replace("**", "")
    assert "Required: Kubernetes (closest in your CV: Docker)" in shown
    assert "Preferred: Terraform" in shown


def test_looking_at_the_list_adds_nothing_and_asks_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, backend = page(monkeypatch)

    assert "user_attested" not in cv_of(at)["skills"]
    assert len(backend.analyze_bodies) == 1


def test_pressing_the_button_with_nothing_ticked_changes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, backend = page(monkeypatch)
    before = copy.deepcopy(cv_of(at))

    button(at, "Add the ticked items and update the score").click().run()

    assert cv_of(at) == before and len(backend.analyze_bodies) == 1
    assert any("Tick at least one item" in t for t in texts(at.tabs[JOB].warning))


def test_a_ticked_skill_is_added_marked_and_the_score_is_asked_for_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, backend = page(monkeypatch)

    boxes(at)[0].check()
    button(at, "Add the ticked items and update the score").click().run()

    assert not at.exception
    skills = cv_of(at)["skills"]
    assert skills["technical_skills"] == ["Python", "FastAPI", "Kubernetes"]
    assert skills["user_attested"] == ["Kubernetes"]
    assert "Terraform" not in skills["technical_skills"]  # not ticked, not added
    assert len(backend.analyze_bodies) == 2
    sent = backend.analyze_bodies[1]["cv"]["skills"]
    assert sent["user_attested"] == ["Kubernetes"] and "Kubernetes" in sent["technical_skills"]
    state = cast(flow.State, at.session_state)
    assert flow.match_is_current(
        state, at.tabs[JOB].text_area[0].value, flow.result_language(state)
    )


def test_after_confirming_the_skill_is_no_longer_offered_and_the_score_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = page(monkeypatch)

    boxes(at)[0].check()
    button(at, "Add the ticked items and update the score").click().run()

    assert len(boxes(at)) == 1 and not boxes(at)[0].value  # only Terraform is left, unticked
    assert any(
        "This score was calculated with 1 item confirmed by you: Kubernetes." in t
        for t in texts(at.tabs[JOB].caption)
    )


def test_two_ticked_skills_are_both_added_and_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = page(monkeypatch)

    for box in boxes(at):
        box.check()
    button(at, "Add the ticked items and update the score").click().run()

    assert cv_of(at)["skills"]["user_attested"] == ["Kubernetes", "Terraform"]
    assert any("calculated with 2 items confirmed by you" in t for t in texts(at.tabs[JOB].caption))


def test_a_stale_analysis_offers_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = page(monkeypatch)

    at.tabs[JOB].text_area[0].set_value("Some other job text that is long enough. " * 5).run()

    assert boxes(at) == []  # the list belongs to the text that was analyzed


def test_no_gap_means_no_list(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    backend.analyze_answer = lambda: httpx2.Response(200, json=analysis_body(90, "GREEN"))

    at, _ = go(monkeypatch, backend, cv=copy.deepcopy(CV_WITH_SKILLS))

    assert boxes(at) == []
    assert not [h for h in at.tabs[JOB].subheader if "not in your CV" in h.value]


def test_the_review_tab_keeps_the_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = page(monkeypatch)
    boxes(at)[0].check()
    button(at, "Add the ticked items and update the score").click().run()

    button(at, "Save changes").click().run()

    assert cv_of(at)["skills"]["user_attested"] == ["Kubernetes"]
    assert REVIEW == 1


def test_results_say_which_skills_were_confirmed_by_the_person(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = analysis_with_gaps()
    extra = {
        "skills": {
            "technical_skills": ["Python", "FastAPI", "Kubernetes"],
            "user_attested": ["Kubernetes"],
        }
    }
    backend.optimize_answer = lambda: httpx2.Response(200, json=optimize_body(cv_extra=extra))
    at, _ = go(monkeypatch, backend, cv=copy.deepcopy(CV_WITH_SKILLS))
    boxes(at)[0].check()
    button(at, "Add the ticked items and update the score").click().run()

    button(at, "Optimize My CV").click().run()

    assert optimized_of(at) is not None
    shown = " ".join(texts(at.tabs[RESULTS].info)).replace("\\", "").replace("**", "")
    assert "Confirmed by you: Kubernetes." in shown
    assert backend.optimize_bodies[0]["cv"]["skills"]["user_attested"] == ["Kubernetes"]


def test_results_without_confirmations_say_nothing_of_the_kind(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = go(monkeypatch, None, cv=copy.deepcopy(CV_WITH_SKILLS))
    button(at, "Optimize My CV").click().run()

    assert not [t for t in texts(at.tabs[RESULTS].info) if "Confirmed by you" in t]


def test_sign_out_clears_the_confirmed_skills(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = page(monkeypatch)
    boxes(at)[0].check()
    button(at, "Add the ticked items and update the score").click().run()

    next(b for b in at.sidebar.button if "Sign out" in b.label).click().run()

    assert at.session_state[flow.PARSED_CV] is None


def test_gap_is_a_plain_value() -> None:
    assert Gap("Go", "mandatory", None, 0.0).requirement == "Go"
