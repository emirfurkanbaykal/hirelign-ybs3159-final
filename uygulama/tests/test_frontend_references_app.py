"""S7-5: the references choice, the prepared PDF and the full comparison (Streamlit's test runner).

The checkbox lives on the Review tab, the PDF and the comparison on the Results tab. All data is
fictional.
"""

import copy
from typing import Any, cast

import httpx2
import pytest
from streamlit.testing.v1 import AppTest

from frontend import flow
from tests.disk_guard import forbid_disk_writes
from tests.frontend_helpers import PDF_OUT, FakeBackend, optimize_body
from tests.test_frontend_app import button, texts
from tests.test_frontend_cv_edit_v2 import LEADERSHIP, REFERENCES, full_cv
from tests.test_frontend_editor_app import REVIEW, parsed_with
from tests.test_frontend_results_app import RESULTS, downloads, go, optimized_of

BOX = "Include references in the PDF"
DELETE = "Delete My Account & Data"
SURE = "Yes, permanently delete everything"
PROJECTS = [
    {
        "name": "Bike Forecast",
        "role": "Team lead",
        "organization_or_supervisor": "Supervisor: Prof. X",
        "start_date": "2026-02",
        "end_date": "2026-09",
        "bullet_points": ["Built a forecast."],
    },
    {"name": "Open Tool", "start_date": "2027-01", "bullet_points": ["Wrote a CLI."]},
]
SKILLS = {
    "technical_skills": ["Python", "SQL", "Docker"],
    "soft_skills": ["Teamwork"],
    "categories": [{"name": "Languages", "skills": ["Python", "SQL"]}],
}


def boxes(at: AppTest, tab: int = REVIEW) -> list[Any]:
    return [c for c in at.tabs[tab].checkbox if c.label == BOX]


def original_cv() -> dict[str, Any]:
    cv = copy.deepcopy(full_cv())
    cv["projects"] = copy.deepcopy(PROJECTS)
    cv["skills"] = copy.deepcopy(SKILLS)
    return cv


def tailored_extra(**changes: Any) -> dict[str, Any]:
    """What the backend sends back for ``original_cv``: the same sections, new summary."""
    extra: dict[str, Any] = {
        "summary": "A new first point.\nA new second point.",
        "projects": copy.deepcopy(PROJECTS),
        "leadership_and_volunteering": copy.deepcopy(LEADERSHIP),
        "references": copy.deepcopy(REFERENCES),
        "skills": copy.deepcopy(SKILLS),
    }
    return extra | changes


def full_page(
    monkeypatch: pytest.MonkeyPatch, *, extra: dict[str, Any] | None = None, **body: Any
) -> tuple[AppTest, FakeBackend]:
    backend = FakeBackend()
    backend.optimize_answer = lambda: httpx2.Response(
        200, json=optimize_body(cv_extra=tailored_extra() if extra is None else extra, **body)
    )
    at, backend = go(monkeypatch, backend, cv=original_cv())
    button(at, "Optimize My CV").click().run()
    assert not at.exception and optimized_of(at) is not None
    return at, backend


def state_of(at: AppTest) -> flow.State:
    return cast(flow.State, at.session_state)


# === the checkbox on the Review tab ===================================================


def test_the_box_is_shown_and_on_when_the_cv_has_references(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = parsed_with(monkeypatch, original_cv())

    assert len(boxes(at)) == 1 and boxes(at)[0].value is True


def test_without_references_there_is_no_box(monkeypatch: pytest.MonkeyPatch) -> None:
    cv = original_cv()
    cv["references"] = []

    at, _ = parsed_with(monkeypatch, cv)

    assert boxes(at) == []


def test_the_box_is_outside_the_form_and_a_click_counts_at_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = parsed_with(monkeypatch, original_cv())

    boxes(at)[0].uncheck().run()  # no "Save changes" needed

    assert not at.exception
    assert flow.include_references(state_of(at)) is False
    assert boxes(at)[0].value is False


def test_the_choice_survives_reruns_and_other_edits(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, original_cv())
    boxes(at)[0].uncheck().run()

    at.run()
    at.tabs[REVIEW].text_input[0].set_value("Someone Else").run()
    button(at, "Save changes").click().run()

    assert flow.include_references(state_of(at)) is False and boxes(at)[0].value is False


def test_the_box_shows_the_choice_the_state_holds(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, original_cv())

    at.session_state[flow.INCLUDE_REFERENCES] = False
    at.run()

    assert boxes(at)[0].value is False
    at.session_state[flow.INCLUDE_REFERENCES] = True
    at.run()
    assert boxes(at)[0].value is True


def test_the_choice_is_kept_while_the_box_is_not_drawn(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, original_cv())
    boxes(at)[0].uncheck().run()

    saved_cv = copy.deepcopy(at.session_state[flow.PARSED_CV])
    at.session_state[flow.PARSED_CV] = {**saved_cv, "references": []}
    at.run()
    assert boxes(at) == []  # no references, no box
    at.session_state[flow.PARSED_CV] = saved_cv
    at.run()

    assert boxes(at)[0].value is False  # the person's choice did not come back as "on"


def test_the_box_is_a_choice_not_a_change_of_the_cv(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, original_cv())
    before = copy.deepcopy(at.session_state[flow.PARSED_CV])

    boxes(at)[0].uncheck().run()

    assert at.session_state[flow.PARSED_CV] == before
    assert flow.cv_reviewed(state_of(at)) is False


def test_the_choice_writes_nothing_to_disk(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, original_cv())

    with forbid_disk_writes():
        boxes(at)[0].uncheck().run()
        boxes(at)[0].check().run()

    assert not at.exception


# === the PDF follows the choice =======================================================


def test_the_choice_goes_with_the_render_request(monkeypatch: pytest.MonkeyPatch) -> None:
    at, backend = full_page(monkeypatch)
    boxes(at)[0].uncheck().run()

    button(at, "Prepare ATS PDF").click().run()

    assert backend.render_bodies[0]["include_references"] is False
    assert "Download ATS PDF" in [d.proto.label for d in downloads(at)]


def test_the_references_are_in_the_pdf_when_nobody_touches_the_box(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, backend = full_page(monkeypatch)

    button(at, "Prepare ATS PDF").click().run()

    assert backend.render_bodies[0]["include_references"] is True
    assert any("included in the PDF" in t for t in texts(at.tabs[RESULTS].caption))


def test_changing_the_box_marks_the_prepared_pdf_as_stale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, backend = full_page(monkeypatch)
    button(at, "Prepare ATS PDF").click().run()
    assert not [i for i in texts(at.tabs[RESULTS].info) if "choices changed" in i]

    boxes(at)[0].uncheck().run()

    assert any("choices changed" in t for t in texts(at.tabs[RESULTS].info))
    assert "Download ATS PDF" not in [d.proto.label for d in downloads(at)]
    assert any("left out of the PDF" in t for t in texts(at.tabs[RESULTS].caption))
    assert at.session_state[flow.PDF_BYTES] == PDF_OUT  # kept, but not offered
    button(at, "Prepare ATS PDF").click().run()
    assert [b["include_references"] for b in backend.render_bodies] == [True, False]
    assert "Download ATS PDF" in [d.proto.label for d in downloads(at)]
    assert not [i for i in texts(at.tabs[RESULTS].info) if "choices changed" in i]


def test_a_cv_without_references_shows_no_references_line_and_never_goes_stale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, backend = full_page(monkeypatch, extra=tailored_extra(references=[]))
    button(at, "Prepare ATS PDF").click().run()

    at.session_state[flow.INCLUDE_REFERENCES] = False
    at.run()

    assert not [t for t in texts(at.tabs[RESULTS].caption) if t.startswith("References: ")]
    assert "Download ATS PDF" in [d.proto.label for d in downloads(at)]
    assert len(backend.render_bodies) == 1


def test_signing_out_and_deleting_the_account_clear_the_choice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = full_page(monkeypatch)
    boxes(at)[0].uncheck().run()
    button(at, "Prepare ATS PDF").click().run()

    next(b for b in at.sidebar.button if "Sign out" in b.label).click().run()

    assert at.session_state[flow.INCLUDE_REFERENCES] is True
    assert at.session_state[flow.PDF_BYTES] is None

    at, _ = full_page(monkeypatch)
    boxes(at)[0].uncheck().run()
    for label in (DELETE, SURE):
        next(b for b in at.sidebar.button if b.label == label).click().run()

    assert at.session_state[flow.INCLUDE_REFERENCES] is True
    assert at.session_state[flow.REFERENCES_BOX] is True
    assert at.session_state[flow.PDF_BYTES] is None and at.session_state[flow.OPTIMIZED] is None


# === the full comparison ==============================================================


def comparison_text(at: AppTest) -> str:
    tab = at.tabs[RESULTS]
    parts = [e.label for e in tab.expander] + texts(tab.caption) + texts(tab.markdown)
    return "\n".join(p.replace("\\", "") for p in parts)


def test_the_comparison_shows_projects_with_role_and_dates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = full_page(monkeypatch)

    shown = comparison_text(at)

    assert "1. Bike Forecast" in shown and "2. Open Tool" in shown
    assert "Team lead, Supervisor: Prof. X | 2026-02 – 2026-09" in shown
    assert "2027-01 –" in shown  # a lone start date ends with a dash
    assert "Projects" in shown


def test_the_comparison_shows_leadership_and_volunteering_with_dates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = full_page(monkeypatch)

    shown = comparison_text(at)

    assert "Leadership and volunteering" in shown
    assert "1. Member at Robotics Club" in shown
    assert "2026-07 – Present" in shown


def test_the_comparison_counts_the_references_and_does_not_show_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = full_page(monkeypatch)

    shown = comparison_text(at)

    assert "References (2): printed exactly as you wrote them" in shown
    assert "Jane Doe" not in shown and "jane.doe@example.com" not in shown


def test_a_changed_summary_is_shown_as_points(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = full_page(monkeypatch)

    shown = comparison_text(at)

    assert "First point" in shown and "A new second point" in shown
    assert any(m.value.startswith("- ") for m in at.tabs[RESULTS].markdown if "point" in m.value)


def test_a_changed_skill_list_is_shown_by_group(monkeypatch: pytest.MonkeyPatch) -> None:
    skills = {**SKILLS, "technical_skills": ["Python", "SQL", "Docker", "FastAPI"]}
    at, _ = full_page(monkeypatch, extra=tailored_extra(skills=skills))

    shown = comparison_text(at)

    assert "Skills" in [e.label for e in at.tabs[RESULTS].expander]
    assert "Languages: Python, SQL" in shown and "Other: Docker, FastAPI" in shown


def test_unchanged_sections_say_so(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = full_page(monkeypatch)

    assert any("No change here" in t for t in texts(at.tabs[RESULTS].caption))
    assert "Skills" not in [e.label for e in at.tabs[RESULTS].expander]


def test_a_changed_project_is_shown_before_and_after(monkeypatch: pytest.MonkeyPatch) -> None:
    changed = copy.deepcopy(PROJECTS)
    changed[0]["bullet_points"] = ["Built a demand forecast used by 3 teams."]
    at, _ = full_page(monkeypatch, extra=tailored_extra(projects=changed))

    shown = comparison_text(at)

    assert "Built a forecast" in shown and "demand forecast used by 3 teams" in shown


# === how many items fell back =========================================================


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        (1, "1 item could not be rewritten safely and stayed exactly as in your original."),
        (3, "3 items could not be rewritten safely and stayed exactly as in your original."),
    ],
)
def test_the_items_that_fell_back_are_counted_in_a_short_note(
    monkeypatch: pytest.MonkeyPatch, count: int, expected: str
) -> None:
    at, _ = full_page(monkeypatch, fallback_items=count)

    assert expected in texts(at.tabs[RESULTS].caption)


@pytest.mark.parametrize("count", [None, 0])
def test_no_fallback_means_no_note(monkeypatch: pytest.MonkeyPatch, count: int | None) -> None:
    at, _ = full_page(monkeypatch, fallback_items=count)

    assert not [t for t in texts(at.tabs[RESULTS].caption) if "could not be rewritten" in t]


def test_only_the_first_changed_entries_are_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    projects = [{"name": f"Project {n}", "bullet_points": [f"old {n}"]} for n in range(1, 5)]
    changed = [
        {**p, "bullet_points": [f"new {n}"]} if n in (1, 2, 3) else p
        for n, p in enumerate(projects, start=1)
    ]
    backend = FakeBackend()
    backend.optimize_answer = lambda: httpx2.Response(
        200, json=optimize_body(cv_extra={"projects": changed})
    )
    cv = {**original_cv(), "projects": projects}
    at, backend = go(monkeypatch, backend, cv=cv)
    button(at, "Optimize My CV").click().run()

    opened = {
        e.label.replace("\\", ""): e.proto.expanded
        for e in at.tabs[RESULTS].expander
        if e.label.replace("\\", "").startswith(tuple("1234"))
    }

    assert opened["1. Project 1"] is True and opened["2. Project 2"] is True
    assert opened["3. Project 3"] is False  # changed, but only two are opened
    assert opened["4. Project 4"] is False  # unchanged
