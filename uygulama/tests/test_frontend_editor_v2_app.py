"""S7-3: the Review tab edits the sections of schema v2 (run by Streamlit's own test runner).

References, leadership and volunteering, project role/supervisor/dates, a position's subtitle,
skill groups and summary bullets: shown, edited, validated, saved, discarded, confirmed.
All data is fictional.
"""

import copy
import logging
from typing import Any

import pytest

from frontend import flow
from tests.disk_guard import forbid_disk_writes
from tests.frontend_helpers import JOB_TEXT
from tests.test_frontend_app import button, texts
from tests.test_frontend_cv_edit_v2 import LEADERSHIP, REFERENCES, full_cv
from tests.test_frontend_editor_app import REVIEW, errors, key, parsed_with, saved


def titles(at: Any) -> list[str]:
    return [e.label for e in at.tabs[REVIEW].expander]


# === what is shown ====================================================================


def test_every_new_section_and_field_is_shown_with_its_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    assert at.text_area(key=key(at, "summary")).value == "First point.\nSecond point."
    assert at.text_input(key=key(at, "work_experience", 0, "subtitle")).value == (
        "AI in Healthcare | Supervisor: Dr. X"
    )
    assert at.text_input(key=key(at, "projects", 0, "role")).value == "Data Engineer"
    assert at.text_input(key=key(at, "projects", 0, "organization_or_supervisor")).value == (
        "Supervisor: Prof. X"
    )
    assert at.text_input(key=key(at, "projects", 0, "start_date")).value == "2026-02"
    assert at.text_input(key=key(at, "projects", 0, "end_date")).value == "2026-09"
    assert at.text_input(key=key(at, "leadership_and_volunteering", 0, "organization")).value == (
        "Robotics Club"
    )
    assert at.text_area(key=key(at, "leadership_and_volunteering", 0, "bullet_points")).value == (
        "Weekly workshops."
    )
    assert at.text_input(key=key(at, "references", 0, "name")).value == "Dr. Jane Doe"
    assert at.text_input(key=key(at, "references", 0, "email")).value == "jane.doe@example.com"
    assert at.text_input(key=key(at, "skill_groups", 0, "name")).value == "Languages"
    assert at.text_area(key=key(at, "skill_groups", 0, "skills")).value == "Python\nSQL"


def test_each_new_section_has_a_title_and_an_empty_slot(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    found = [title.replace("\\", "") for title in titles(at)]  # the markdown escapes

    for expected in (
        "1. Dr. Jane Doe",
        "Add a reference",
        "1. Robotics Club",
        "Add a leadership or volunteering role",
        "1. Languages",
        "2. Tools",
        "Add a skill group",
    ):
        assert expected in found
    headers = texts(at.tabs[REVIEW].subheader)
    assert "References" in headers and "Leadership and volunteering" in headers


def test_references_are_labelled_as_other_peoples_details(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    assert any("never sent to the AI" in text for text in texts(at.tabs[REVIEW].caption))


def test_a_cv_without_the_new_sections_still_opens_with_empty_slots(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = parsed_with(monkeypatch, {"contact": {"full_name": "Ada Test"}})

    assert not at.exception
    assert "Add a reference" in titles(at) and "Add a skill group" in titles(at)


# === nothing changed ==================================================================


def test_confirming_without_a_change_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    button(at, "Confirm & Continue").click().run()

    assert saved(at) == full_cv()
    assert any("No changes to save" in text for text in texts(at.success))
    assert at.session_state[flow.CV_REVIEWED] is True


def test_empty_new_sections_that_the_cv_had_stay_as_they_were(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cv = full_cv()
    cv["references"] = []
    cv["leadership_and_volunteering"] = []
    cv["skills"]["categories"] = []
    at, _ = parsed_with(monkeypatch, cv)

    button(at, "Confirm & Continue").click().run()

    assert saved(at) == cv
    assert any("No changes to save" in text for text in texts(at.success))


# === editing each new section =========================================================


def test_a_reference_can_be_edited(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    at.text_input(key=key(at, "references", 0, "title")).set_value("Head of lab")
    button(at, "Save changes").click().run()

    cv = saved(at)
    assert cv["references"][0]["title"] == "Head of lab"
    assert cv["references"][1] == REFERENCES[1]
    assert any("Changed: References" in text for text in texts(at.success))


def test_a_reference_can_be_added_in_the_empty_slot(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    at.text_input(key=key(at, "references", 2, "name")).set_value("Cem Test")
    at.text_input(key=key(at, "references", 2, "phone")).set_value("+90 555 000 00 02")
    button(at, "Save changes").click().run()

    added = saved(at)["references"][2]
    assert (added["name"], added["phone"], added["email"]) == (
        "Cem Test",
        "+90 555 000 00 02",
        None,
    )


def test_a_reference_can_be_removed(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    at.checkbox(key=key(at, "references", 0, "remove")).check()
    button(at, "Save changes").click().run()

    assert [r["name"] for r in saved(at)["references"]] == ["Prof. John Roe"]


def test_a_reference_without_a_name_is_refused_and_the_cv_is_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    at.text_input(key=key(at, "references", 2, "email")).set_value("someone@example.com")
    button(at, "Save changes").click().run()

    assert any("Reference 3: fill in the name, or remove the entry." in e for e in errors(at))
    assert saved(at) == full_cv()  # the session keeps the CV it had


def test_a_leadership_role_can_be_edited_added_and_removed(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    at.text_input(key=key(at, "leadership_and_volunteering", 0, "role")).set_value("President")
    at.text_area(key=key(at, "leadership_and_volunteering", 0, "bullet_points")).set_value(
        "• Ran workshops\n• Led 4 people"
    )
    at.text_input(key=key(at, "leadership_and_volunteering", 1, "role")).set_value("Volunteer")
    button(at, "Save changes").click().run()

    roles = saved(at)["leadership_and_volunteering"]
    assert roles[0]["role"] == "President"
    assert roles[0]["bullet_points"] == ["Ran workshops", "Led 4 people"]
    assert roles[1]["role"] == "Volunteer"

    at.checkbox(key=key(at, "leadership_and_volunteering", 0, "remove")).check()
    button(at, "Save changes").click().run()
    assert [r["role"] for r in saved(at)["leadership_and_volunteering"]] == ["Volunteer"]


def test_a_leadership_role_needs_an_organization_or_a_role(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    at.text_area(key=key(at, "leadership_and_volunteering", 1, "bullet_points")).set_value("Did x")
    button(at, "Save changes").click().run()

    assert any("Leadership or volunteering role 2: fill in" in text for text in errors(at))
    assert saved(at) == full_cv()


def test_the_project_role_supervisor_dates_and_the_position_subtitle_can_be_edited(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    at.text_input(key=key(at, "work_experience", 0, "subtitle")).set_value("New topic")
    at.text_input(key=key(at, "projects", 0, "role")).set_value("Lead")
    at.text_input(key=key(at, "projects", 0, "organization_or_supervisor")).set_value("Prof. Y")
    at.text_input(key=key(at, "projects", 0, "start_date")).set_value("2026-01")
    at.text_input(key=key(at, "projects", 0, "end_date")).set_value("sometime")
    button(at, "Save changes").click().run()

    cv = saved(at)
    assert cv["work_experience"][0]["subtitle"] == "New topic"
    project = cv["projects"][0]
    assert (project["role"], project["organization_or_supervisor"]) == ("Lead", "Prof. Y")
    assert (project["start_date"], project["end_date"]) == ("2026-01", "sometime")
    warnings = [text.replace("\\", "") for text in texts(at.warning)]
    assert any("sometime" in text and "YYYY-MM" in text for text in warnings)


def test_the_summary_is_edited_as_points_one_per_line(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    at.text_area(key=key(at, "summary")).set_value("• Built tools\n\n• Led a team of 4")
    button(at, "Save changes").click().run()

    assert saved(at)["summary"] == "Built tools\nLed a team of 4"
    assert any("Changed: Summary" in text for text in texts(at.success))


def test_a_skill_group_can_be_renamed_added_and_removed(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    at.text_input(key=key(at, "skill_groups", 0, "name")).set_value("Programming")
    at.text_input(key=key(at, "skill_groups", 2, "name")).set_value("Data")
    at.text_area(key=key(at, "skill_groups", 2, "skills")).set_value("Pandas")
    at.checkbox(key=key(at, "skill_groups", 1, "remove")).check()
    button(at, "Save changes").click().run()

    assert saved(at)["skills"]["categories"] == [
        {"name": "Programming", "skills": ["Python", "SQL"]},
        {"name": "Data", "skills": ["Pandas"]},
    ]


def test_a_new_skill_typed_in_a_group_is_added_to_the_list_and_the_person_is_told(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    at.text_area(key=key(at, "skill_groups", 1, "skills")).set_value("Git\nDocker")
    button(at, "Save changes").click().run()

    skills = saved(at)["skills"]
    assert skills["technical_skills"][-1] == "Docker"
    assert skills["categories"][1]["skills"] == ["Git", "Docker"]
    warnings = [text.replace("\\", "") for text in texts(at.warning)]
    assert any("Docker added to your technical skills" in text for text in warnings)


def test_a_group_with_skills_but_no_name_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    at.text_area(key=key(at, "skill_groups", 2, "skills")).set_value("Python")
    button(at, "Save changes").click().run()

    assert any("Skill group 3: fill in the name, or remove the group." in e for e in errors(at))
    assert saved(at) == full_cv()


# === discard and confirm keep working =================================================


def test_discard_throws_away_what_was_typed_in_the_new_sections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())
    before = at.session_state[flow.EDIT_GENERATION]
    at.text_input(key=key(at, "references", 0, "name")).set_value("Typed, not saved")
    at.text_area(key=key(at, "skill_groups", 0, "skills")).set_value("Typed")
    at.text_area(key=key(at, "summary")).set_value("Typed")

    button(at, "Discard unsaved changes").click().run()

    assert at.session_state[flow.EDIT_GENERATION] == before + 1
    assert at.text_input(key=key(at, "references", 0, "name")).value == "Dr. Jane Doe"
    assert at.text_area(key=key(at, "skill_groups", 0, "skills")).value == "Python\nSQL"
    assert at.text_area(key=key(at, "summary")).value == "First point.\nSecond point."
    assert saved(at) == full_cv()


def test_confirm_saves_the_edits_and_goes_on_to_the_job(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    at.text_input(key=key(at, "references", 1, "title")).set_value("Professor")
    button(at, "Confirm & Continue").click().run()

    assert saved(at)["references"][1]["title"] == "Professor"
    assert at.session_state[flow.CV_REVIEWED] is True
    assert at.session_state["main_tabs"] == "Job match"


def test_a_save_asks_for_a_new_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())
    button(at, "Confirm & Continue").click().run()

    at.text_input(key=key(at, "references", 1, "title")).set_value("Professor")
    button(at, "Save changes").click().run()

    assert at.session_state[flow.CV_REVIEWED] is False


# === the guardrails ===================================================================


def test_the_parsed_cv_is_never_changed_in_place(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())
    original = at.session_state[flow.PARSED_CV]
    snapshot = copy.deepcopy(original)

    at.text_input(key=key(at, "references", 2, "email")).set_value("x@example.com")
    button(at, "Save changes").click().run()  # refused: no name
    assert original == snapshot
    at.text_input(key=key(at, "references", 2, "name")).set_value("Cem Test")
    at.checkbox(key=key(at, "references", 0, "remove")).check()
    button(at, "Save changes").click().run()  # saved

    assert original == snapshot  # the old object is untouched: the saved CV is a new one
    assert saved(at) is not original and saved(at)["references"][-1]["name"] == "Cem Test"


def test_nothing_is_written_to_disk_while_editing(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    with forbid_disk_writes():
        at.text_input(key=key(at, "references", 0, "name")).set_value("Ada Example")
        at.text_area(key=key(at, "skill_groups", 0, "skills")).set_value("Python")
        button(at, "Save changes").click().run()
        button(at, "Discard unsaved changes").click().run()

    assert not at.exception


def test_no_value_of_the_cv_is_logged_while_editing(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    at, _ = parsed_with(monkeypatch, full_cv())

    with caplog.at_level(logging.DEBUG):
        at.text_input(key=key(at, "references", 0, "name")).set_value("SECRET-NAME-7431")
        at.text_input(key=key(at, "references", 0, "email")).set_value("secret7431@example.com")
        button(at, "Save changes").click().run()

    assert "SECRET-NAME-7431" not in caplog.text and "secret7431" not in caplog.text
    assert "Jane Doe" not in caplog.text and "Robotics Club" not in caplog.text


def test_the_analysis_is_sent_the_edited_sections(monkeypatch: pytest.MonkeyPatch) -> None:
    at, backend = parsed_with(monkeypatch, full_cv())
    at.text_input(key=key(at, "references", 0, "title")).set_value("Head of lab")
    at.text_input(key=key(at, "skill_groups", 0, "name")).set_value("Programming")
    button(at, "Confirm & Continue").click().run()
    at.tabs[2].text_area[0].set_value(JOB_TEXT).run()

    button(at, "Analyze Match").click().run()

    sent = backend.analyze_bodies[-1]["cv"]
    assert sent["references"][0]["title"] == "Head of lab"
    assert sent["leadership_and_volunteering"] == LEADERSHIP
    assert sent["skills"]["categories"][0]["name"] == "Programming"
