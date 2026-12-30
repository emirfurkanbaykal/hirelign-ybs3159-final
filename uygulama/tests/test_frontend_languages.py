"""S8-3, the page: spoken languages the posting asks for, confirmed with a level the person picks.

A language has a box and a level picker (A1 to C2) that starts at the level the posting asks for.
Nothing is added without the click and a level. The language goes into the Languages section in
the CV's own format; experience, projects and the summary are never touched. All data is
fictional.
"""

import copy
from typing import Any, cast

import httpx2
import pytest

from frontend import flow, languages
from frontend.client import BackendError
from frontend.cv_edit import MAX_ENTRIES, draft_from_cv
from frontend.match import parse_match_result
from frontend.optimize import _places
from tests.frontend_helpers import CV, FakeBackend, analysis_body, optimize_body
from tests.test_frontend_app import button, texts
from tests.test_frontend_attested import CV_WITH_SKILLS, JOB, built
from tests.test_frontend_results_app import RESULTS, go

BUTTON = "Add the ticked items and update the score"
LANGUAGE_BOX = "I have this language"
GAPS: list[dict[str, Any]] = [
    {"requirement": "Kubernetes", "kind": "mandatory", "closest": None, "similarity": 0.1},
    {
        "requirement": "German (B2)",
        "kind": "mandatory",
        "closest": "Almanca (B1)",
        "similarity": 0.0,
        "type": "language",
    },
    {
        "requirement": "French",
        "kind": "preferred",
        "closest": None,
        "similarity": 0.0,
        "type": "language",
    },
]
JOB_FACTS: dict[str, Any] = {
    "language_requirements": [{"name": "German", "level": "B2"}, {"name": "French", "level": None}],
    "other_requirements": ["Bachelor's degree", "Portfolio"],
}
TR_LANGUAGES = [
    {"name": "Türkçe", "proficiency": "Ana dil (C2)"},
    {"name": "İngilizce", "proficiency": "Orta-üstü (B2)"},
]


def cv_with_languages(items: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    cv = copy.deepcopy(CV_WITH_SKILLS)
    cv["languages"] = copy.deepcopy(TR_LANGUAGES if items is None else items)
    cv["summary"] = "Backend developer."
    cv["projects"] = [{"name": "Demo", "bullet_points": ["Built a demo"]}]
    return cv


def state_with(cv: dict[str, Any] | None = None) -> flow.State:
    body = analysis_body(40, "YELLOW", missing=["Kubernetes"], gaps=copy.deepcopy(GAPS))
    body["job"].update(copy.deepcopy(JOB_FACTS))
    state: flow.State = {}
    flow.init_state(state)
    state[flow.PARSED_CV] = copy.deepcopy(cv or cv_with_languages())
    state[flow.MATCH_RESULTS] = parse_match_result(body)
    return state


# === what is offered ===================================================================


def test_each_missing_language_is_offered_with_the_level_the_posting_asks_for() -> None:
    offers = flow.missing_languages(state_with())

    assert [(o.name, o.level, o.kind) for o in offers] == [
        ("German", "B2", "mandatory"),
        ("French", None, "preferred"),
    ]
    assert offers[0].closest == "Almanca (B1)"


def test_a_skill_is_not_offered_as_a_language_and_the_other_way_round() -> None:
    state = state_with()

    assert [g.requirement for g in flow.missing_skills(state)] == ["Kubernetes"]
    assert "Kubernetes" not in [o.name for o in flow.missing_languages(state)]


def test_nothing_is_offered_without_an_analysis() -> None:
    state: flow.State = {}
    flow.init_state(state)

    assert flow.missing_languages(state) == ()


def test_a_language_is_offered_once() -> None:
    twice = [*GAPS, copy.deepcopy(GAPS[1])]
    body = analysis_body(40, "YELLOW", gaps=twice)
    body["job"].update(copy.deepcopy(JOB_FACTS))
    state = state_with()
    state[flow.MATCH_RESULTS] = parse_match_result(body)

    assert [o.name for o in flow.missing_languages(state)].count("German") == 1


# === confirming ========================================================================


def test_a_language_needs_a_level() -> None:
    state = state_with()
    before = copy.deepcopy(state[flow.PARSED_CV])

    assert flow.confirm_languages(state, {"German": None}) == 0
    assert flow.confirm_languages(state, {"German": "B3"}) == 0
    assert flow.confirm_languages(state, {"German": ""}) == 0
    assert state[flow.PARSED_CV] == before


def test_only_an_offered_language_can_be_added() -> None:
    state = state_with()
    before = copy.deepcopy(state[flow.PARSED_CV])

    assert flow.confirm_languages(state, {"Klingon": "C1"}) == 0
    assert state[flow.PARSED_CV] == before


def test_a_confirmed_language_goes_into_languages_in_the_cvs_own_format() -> None:
    state = state_with()

    assert flow.confirm_languages(state, {"German": "B2"}) == 1

    cv = state[flow.PARSED_CV]
    assert cv["languages"][-1] == {"name": "Almanca", "proficiency": "Orta-üstü (B2)"}
    assert cv["skills"]["user_attested_languages"] == ["Almanca"]
    assert flow.confirmed_languages(cv) == ("Almanca",) and flow.confirmed_count(cv) == 1


def test_the_level_is_the_one_the_person_chose_not_the_postings() -> None:
    state = state_with()

    flow.confirm_languages(state, {"German": "B1"})

    assert state[flow.PARSED_CV]["languages"][-1]["proficiency"] == "Orta (B1)"


def test_nothing_else_of_the_cv_changes() -> None:
    state = state_with()
    before = copy.deepcopy(state[flow.PARSED_CV])

    flow.confirm_languages(state, {"German": "B2"})

    after = state[flow.PARSED_CV]
    for section in ("work_experience", "projects", "summary"):
        assert after[section] == before[section], section
    assert {k: v for k, v in after.items() if k not in ("languages", "skills")} == {
        k: v for k, v in before.items() if k not in ("languages", "skills")
    }
    assert after["skills"]["technical_skills"] == before["skills"]["technical_skills"]
    assert after["languages"][:-1] == before["languages"]


def test_the_edit_form_is_rebuilt_after_a_confirmation() -> None:
    state = state_with()
    generation = flow.edit_generation(state)

    flow.confirm_languages(state, {"German": "B2"})

    assert flow.edit_generation(state) == generation + 1


def test_a_language_the_cv_already_lists_gets_the_new_level() -> None:
    cv = cv_with_languages([{"name": "Almanca", "proficiency": "Orta (B1)"}])
    state = state_with(cv)

    flow.confirm_languages(state, {"German": "B2"})

    assert state[flow.PARSED_CV]["languages"] == [
        {"name": "Almanca", "proficiency": "Orta-üstü (B2)"}
    ]
    assert state[flow.PARSED_CV]["skills"]["user_attested_languages"] == ["Almanca"]


def test_a_cv_that_writes_bare_codes_gets_a_bare_code() -> None:
    cv = cv_with_languages([{"name": "English", "proficiency": "C1"}])
    state = state_with(cv)

    flow.confirm_languages(state, {"German": "B2"})

    assert state[flow.PARSED_CV]["languages"][-1] == {"name": "German", "proficiency": "B2"}


def test_two_languages_are_both_added() -> None:
    state = state_with()

    assert flow.confirm_languages(state, {"German": "B2", "French": "A2"}) == 2

    assert state[flow.PARSED_CV]["skills"]["user_attested_languages"] == ["Almanca", "Fransızca"]


def test_a_confirmed_language_is_not_offered_again_once_the_analysis_has_it() -> None:
    state = state_with()
    flow.confirm_languages(state, {"German": "B2"})

    # the same analysis is stale after the change; a fresh one no longer lists the gap
    body = analysis_body(60, "YELLOW", gaps=[copy.deepcopy(GAPS[2])])
    body["job"].update(copy.deepcopy(JOB_FACTS))
    state[flow.MATCH_RESULTS] = parse_match_result(body)

    assert [o.name for o in flow.missing_languages(state)] == ["French"]


def test_confirming_without_a_cv_is_refused() -> None:
    state: flow.State = {}
    flow.init_state(state)

    with pytest.raises(BackendError):
        flow.confirm_languages(state, {"German": "B2"})


# === the level text ====================================================================


@pytest.mark.parametrize(
    ("level", "items", "text"),
    [
        ("B2", TR_LANGUAGES, "Orta-üstü (B2)"),
        ("C1", TR_LANGUAGES, "İleri (C1)"),
        ("B2", [{"name": "English", "proficiency": "C1"}], "B2"),
        ("B2", [{"name": "English", "proficiency": "Advanced (C1)"}], "Upper-intermediate (B2)"),
        ("B1", [], "Intermediate (B1)"),
        ("B1", [{"name": "Türkçe", "proficiency": "Native"}], "Orta (B1)"),
        ("B2", [{"name": "German", "proficiency": "Fluent (B2)"}], "Fluent (B2)"),
    ],
)
def test_level_text(level: str, items: list[dict[str, Any]], text: str) -> None:
    assert languages.level_text(level, items) == text


def test_an_invalid_level_is_refused_never_guessed() -> None:
    for bad in ("", "B3", "native", "b2"):
        with pytest.raises(ValueError):
            languages.level_text(bad, TR_LANGUAGES)


def test_language_names_in_the_cvs_own_language() -> None:
    assert languages.name_in_cv_style("German", TR_LANGUAGES) == "Almanca"
    assert (
        languages.name_in_cv_style("German", [{"name": "English", "proficiency": "C1"}]) == "German"
    )
    assert languages.name_in_cv_style("Klingon", TR_LANGUAGES) == "Klingon"


def test_levels_are_a1_to_c2_with_a_hint_each() -> None:
    assert languages.LEVELS == ("A1", "A2", "B1", "B2", "C1", "C2")
    assert set(languages.LEVEL_HINTS) == set(languages.LEVELS)


# === the edit form keeps the confirmation ===============================================


def test_the_form_keeps_a_confirmed_language_while_it_is_listed() -> None:
    state = state_with()
    flow.confirm_languages(state, {"German": "B2"})
    draft = draft_from_cv(state[flow.PARSED_CV])

    assert built(draft)["skills"]["user_attested_languages"] == ["Almanca"]


def test_taking_the_language_out_takes_the_confirmation_out() -> None:
    state = state_with()
    flow.confirm_languages(state, {"German": "B2"})
    draft = draft_from_cv(state[flow.PARSED_CV])
    draft["languages"] = [row for row in draft["languages"] if row.get("name") != "Almanca"]

    assert "user_attested_languages" not in built(draft)["skills"] or (
        built(draft)["skills"]["user_attested_languages"] == []
    )


def test_the_form_never_confirms_a_language_by_itself() -> None:
    draft = draft_from_cv(cv_with_languages())
    draft["languages"].append({"name": "Almanca", "proficiency": "B2"})  # typed in the table

    assert "user_attested_languages" not in built(draft)["skills"]


def test_the_plain_sample_cv_is_still_valid() -> None:
    assert isinstance(CV, dict)


# === the failed places of the optimization =============================================


def test_places_keeps_places_and_drops_junk() -> None:
    raw = [
        "summary",
        "work_experience[1]",
        "work_experience[0].bullet_points[2]",
        5,
        None,
        "<b>x</b>",
        "a b",
    ]

    assert _places(raw) == ("summary", "work_experience[1]", "work_experience[0].bullet_points[2]")
    assert _places("summary") == () and _places(None) == ()


def test_places_are_capped() -> None:
    assert len(_places(["summary"] * 500)) == 200


# === the page ==========================================================================


def analysis_with_languages() -> FakeBackend:
    backend = FakeBackend()
    body = analysis_body(40, "YELLOW", missing=["Kubernetes"], gaps=copy.deepcopy(GAPS))
    body["job"].update(copy.deepcopy(JOB_FACTS))
    backend.analyze_answer = lambda: httpx2.Response(200, json=body)
    return backend


def page(monkeypatch: pytest.MonkeyPatch) -> tuple[Any, FakeBackend]:
    return go(monkeypatch, analysis_with_languages(), cv=cv_with_languages())


def language_boxes(at: Any) -> list[Any]:
    return [c for c in at.tabs[JOB].checkbox if c.label == LANGUAGE_BOX]


def pickers(at: Any) -> list[Any]:
    return [s for s in at.tabs[JOB].selectbox if s.label.startswith("Your level in")]


def cv_of(at: Any) -> dict[str, Any]:
    return cast(dict[str, Any], at.session_state[flow.PARSED_CV])


def test_a_missing_language_has_a_box_and_a_level_picker_at_the_postings_level(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = page(monkeypatch)

    assert len(language_boxes(at)) == 2 and not any(b.value for b in language_boxes(at))
    german, french = pickers(at)
    assert german.value == "B2" and french.value is None  # the posting names no level for French
    assert list(german.options) == [
        "A1 (beginner)",
        "A2 (elementary)",
        "B1 (intermediate)",
        "B2 (upper-intermediate)",
        "C1 (advanced)",
        "C2 (proficient or native)",
    ]


def test_other_requirements_are_information_with_no_box(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = page(monkeypatch)

    shown = " ".join(texts(at.tabs[JOB].markdown)).replace("\\", "")
    assert "Bachelor's degree" in shown and "Portfolio" in shown
    labels = [c.label for c in at.tabs[JOB].checkbox]
    assert len(labels) == 3  # one skill and two languages: no box for the degree or the portfolio


def test_looking_at_the_page_adds_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    at, backend = page(monkeypatch)

    assert "user_attested_languages" not in cv_of(at)["skills"]
    assert cv_of(at)["languages"] == TR_LANGUAGES and len(backend.analyze_bodies) == 1


def test_a_picked_level_without_the_click_adds_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    at, backend = page(monkeypatch)

    pickers(at)[0].select("B1")
    button(at, BUTTON).click().run()

    assert cv_of(at)["languages"] == TR_LANGUAGES and len(backend.analyze_bodies) == 1
    assert any("Tick at least one item" in t for t in texts(at.tabs[JOB].warning))


def test_a_ticked_language_without_a_level_adds_nothing_and_says_why(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, backend = page(monkeypatch)

    language_boxes(at)[1].check()  # French: the posting names no level
    button(at, BUTTON).click().run()

    assert cv_of(at)["languages"] == TR_LANGUAGES and len(backend.analyze_bodies) == 1
    assert any("Choose your level for French" in t for t in texts(at.tabs[JOB].warning))


def test_a_ticked_language_is_added_with_the_chosen_level_and_the_score_asked_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, backend = page(monkeypatch)

    language_boxes(at)[0].check()
    button(at, BUTTON).click().run()

    assert not at.exception
    cv = cv_of(at)
    assert cv["languages"][-1] == {"name": "Almanca", "proficiency": "Orta-üstü (B2)"}
    assert cv["skills"]["user_attested_languages"] == ["Almanca"]
    assert len(backend.analyze_bodies) == 2
    sent = backend.analyze_bodies[1]["cv"]
    assert sent["skills"]["user_attested_languages"] == ["Almanca"]
    assert sent["work_experience"] == cv_with_languages()["work_experience"]
    assert sent["projects"] == cv_with_languages()["projects"]


def test_a_changed_level_is_the_one_added(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = page(monkeypatch)

    pickers(at)[0].select("C1")
    language_boxes(at)[0].check()
    button(at, BUTTON).click().run()

    assert cv_of(at)["languages"][-1]["proficiency"] == "İleri (C1)"


def test_a_skill_and_a_language_are_added_together_and_counted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = page(monkeypatch)

    [c for c in at.tabs[JOB].checkbox if c.label == "I have this skill"][0].check()
    language_boxes(at)[0].check()
    button(at, BUTTON).click().run()

    cv = cv_of(at)
    assert cv["skills"]["user_attested"] == ["Kubernetes"]
    assert cv["skills"]["user_attested_languages"] == ["Almanca"]
    assert any("calculated with 2 items confirmed by you" in t for t in texts(at.tabs[JOB].caption))


# === the result screen =================================================================


def results_page(monkeypatch: pytest.MonkeyPatch, **body: Any) -> Any:
    backend = analysis_with_languages()
    extra = {
        "languages": [*TR_LANGUAGES, {"name": "Almanca", "proficiency": "Orta-üstü (B2)"}],
        "skills": {"technical_skills": ["Python"], "user_attested_languages": ["Almanca"]},
    }
    backend.optimize_answer = lambda: httpx2.Response(
        200, json=optimize_body(cv_extra=extra, **body)
    )
    at, _ = go(monkeypatch, backend, cv=cv_with_languages())
    language_boxes(at)[0].check()
    button(at, BUTTON).click().run()
    button(at, "Optimize My CV").click().run()
    assert not at.exception
    return at


def test_the_result_screen_says_how_many_items_the_score_used(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = results_page(monkeypatch)

    info = " ".join(texts(at.tabs[RESULTS].info)).replace("\\", "").replace("**", "")
    assert "Confirmed by you: Almanca." in info
    assert "The score was calculated with 1 item confirmed by you." in info


def test_the_fallback_note_says_which_items_went_back(monkeypatch: pytest.MonkeyPatch) -> None:
    at = results_page(
        monkeypatch,
        fallback_items=3,
        fallback_where=["summary", "work_experience[1]", "work_experience[0].bullet_points[2]"],
    )

    shown = texts(at.tabs[RESULTS].caption)
    assert "3 items could not be rewritten safely and stayed exactly as in your original." in shown
    assert "Back to the original: Summary; Experience 2; Experience 1, bullet 3" in shown


def test_a_fallback_without_places_still_gets_its_count(monkeypatch: pytest.MonkeyPatch) -> None:
    at = results_page(monkeypatch, fallback_items=1)

    shown = texts(at.tabs[RESULTS].caption)
    assert "1 item could not be rewritten safely and stayed exactly as in your original." in shown
    assert not [t for t in shown if t.startswith("Back to the original")]


def test_a_language_beyond_the_section_limit_is_not_added() -> None:
    full = [{"name": f"Language {n}", "proficiency": "B1"} for n in range(MAX_ENTRIES)]
    state = state_with(cv_with_languages(full))
    before = copy.deepcopy(state[flow.PARSED_CV])

    assert flow.confirm_languages(state, {"German": "B2"}) == 0
    assert state[flow.PARSED_CV] == before


def test_a_level_in_a_turkish_word_gives_a_turkish_word_even_for_english_names() -> None:
    items = [{"name": "English", "proficiency": "Orta-üstü (B2)"}]

    assert languages.level_text("C1", items) == "İleri (C1)"


def test_a_level_the_posting_writes_wrongly_is_not_offered_as_a_level() -> None:
    gaps = [
        {
            "requirement": "German (B3)",
            "kind": "mandatory",
            "closest": None,
            "similarity": 0.0,
            "type": "language",
        }
    ]
    body = analysis_body(40, "YELLOW", gaps=gaps)
    state = state_with()
    state[flow.MATCH_RESULTS] = parse_match_result(body)

    assert [(o.name, o.level) for o in flow.missing_languages(state)] == [("German (B3)", None)]
