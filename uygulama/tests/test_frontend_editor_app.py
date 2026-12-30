"""The Review and edit tab (S6-3), run by Streamlit's own test runner against a fake backend."""

import copy
from typing import Any

import httpx2
import pytest
from streamlit.proto.Dataframe_pb2 import Dataframe
from streamlit.testing.v1 import AppTest

from frontend import flow
from tests.frontend_helpers import JOB_TEXT, PDF, FakeBackend
from tests.test_frontend_app import button, ready, settings_env, texts  # noqa: F401
from tests.test_frontend_cv_edit import rich_cv

REVIEW = 1  # the position of the tab


def parsed_with(
    monkeypatch: pytest.MonkeyPatch, cv: dict[str, Any] | None = None
) -> tuple[AppTest, FakeBackend]:
    backend = FakeBackend()
    answer = rich_cv() if cv is None else cv
    backend.parse_answer = lambda: httpx2.Response(200, json=answer)
    at = ready(monkeypatch, backend)
    at.file_uploader[0].upload("cv.pdf", PDF, "application/pdf").run()
    button(at, "Parse CV").click().run()
    assert not at.exception
    return at, backend


def key(at: AppTest, *parts: object) -> str:
    generation = at.session_state[flow.EDIT_GENERATION]
    return "_".join(["ed", str(generation), *(str(p) for p in parts)])


def saved(at: AppTest) -> dict[str, Any]:
    value = at.session_state[flow.PARSED_CV]
    assert isinstance(value, dict)
    return value


def errors(at: AppTest) -> list[str]:
    """The error texts as a person reads them (the markdown escapes are not part of the words)."""
    return [text.replace("\\", "") for text in texts(at.error)]


# === what is shown ====================================================================


def test_the_tabs_are_upload_review_and_job_match(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)

    assert [t.label for t in at.tabs] == [
        "Upload and parse",
        "Review and edit",
        "Job match",
        "Results",
    ]


def test_the_parsed_data_is_shown_in_editable_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)
    cv = rich_cv()

    assert at.text_input(key=key(at, "contact", "full_name")).value == "Ayşe Yılmaz"
    assert at.text_input(key=key(at, "contact", "email")).value == "a@b.co"
    assert at.text_area(key=key(at, "summary")).value == cv["summary"]
    assert at.text_input(key=key(at, "education", 0, "institution")).value == "Uni"
    assert at.text_input(key=key(at, "education", 0, "gpa")).value == "3.4/4"
    assert at.text_input(key=key(at, "work_experience", 0, "company")).value == "Acme"
    assert at.text_input(key=key(at, "work_experience", 0, "end_date")).value == "Present"
    assert at.text_area(key=key(at, "work_experience", 0, "bullet_points")).value == (
        "Built a model\nWrote tests"
    )
    assert at.text_input(key=key(at, "projects", 0, "name")).value == "Shop"
    assert at.text_area(key=key(at, "projects", 0, "technologies")).value == "Docker"
    assert at.text_input(key=key(at, "certifications", 0, "issuer")).value == "Org"
    assert at.text_input(key=key(at, "languages", 0, "proficiency")).value == "B2"


def test_the_skills_are_in_two_tables_you_can_add_rows_to(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)

    tables = at.tabs[REVIEW].dataframe

    assert len(tables) == 2
    assert {t.proto.editing_mode for t in tables} == {
        Dataframe.EditingMode.DYNAMIC
    }  # add and delete


def test_every_section_has_an_empty_slot_to_add_an_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)

    titles = [e.label for e in at.tabs[REVIEW].expander]

    for singular in (
        "work experience entry",
        "education entry",
        "project",
        "certification",
        "language",
    ):
        assert f"Add a {singular}" in titles


def test_an_entry_is_titled_by_its_name(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)

    titles = [e.label for e in at.tabs[REVIEW].expander]

    assert "1. Acme" in titles and "1. Uni" in titles and "1. Shop" in titles


def test_the_buttons_and_the_status_are_there(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)

    labels = [b.label for b in at.tabs[REVIEW].button]

    assert "Save changes" in labels and "Confirm & Continue" in labels
    assert "Discard unsaved changes" in labels
    assert any("Not confirmed yet" in t for t in texts(at.tabs[REVIEW].markdown))


def test_without_a_parsed_cv_there_is_nothing_to_edit(monkeypatch: pytest.MonkeyPatch) -> None:
    at = ready(monkeypatch)

    assert any("Nothing to review yet" in t for t in texts(at.tabs[REVIEW].info))
    assert len(at.tabs[REVIEW].text_input) == 0


def test_a_cv_of_an_unexpected_shape_still_opens(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch, {"personal": {"full_name": "Ada"}, "skills": ["python"]})

    assert not at.exception
    assert at.text_input(key=key(at, "contact", "full_name")).value == ""


def test_text_from_the_cv_cannot_inject_markup_into_the_titles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cv = rich_cv()
    cv["work_experience"][0]["company"] = "**Bold** [click](http://evil.example) <b>x</b>"
    at, _ = parsed_with(monkeypatch, cv)

    title = next(e.label for e in at.tabs[REVIEW].expander if e.label.startswith("1. \\*\\*"))

    assert "\\[click\\]\\(http" in title and "\\<b\\>" in title


# === nothing changes until a button is pressed =======================================


def test_typing_changes_nothing_in_the_session(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)
    before = copy.deepcopy(saved(at))

    at.text_input(key=key(at, "contact", "full_name")).set_value("Someone Else")
    at.text_area(key=key(at, "summary")).set_value("Changed text").run()

    assert saved(at) == before


def test_leaving_the_tab_without_saving_keeps_the_original(monkeypatch: pytest.MonkeyPatch) -> None:
    at, backend = parsed_with(monkeypatch)
    at.text_input(key=key(at, "contact", "full_name")).set_value("Unsaved")

    at.tabs[2].text_area[0].set_value(JOB_TEXT).run()  # go and use the job tab
    button(at, "Analyze Match").click().run()

    assert backend.analyze_bodies[-1]["cv"] == rich_cv()  # the analysis used the saved CV


def test_discarding_brings_back_the_saved_values(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)
    at.text_input(key=key(at, "contact", "full_name")).set_value("Unsaved").run()
    old = key(at, "contact", "full_name")

    button(at, "Discard unsaved changes").click().run()

    assert at.text_input(key=key(at, "contact", "full_name")).value == "Ayşe Yılmaz"
    assert key(at, "contact", "full_name") != old
    assert saved(at) == rich_cv()


# === saving ===========================================================================


def test_save_puts_the_corrections_in_the_session_cv(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)
    at.text_input(key=key(at, "contact", "full_name")).set_value("Ayşe Y.")
    at.text_input(key=key(at, "work_experience", 0, "end_date")).set_value("2024-01")
    at.text_area(key=key(at, "work_experience", 0, "bullet_points")).set_value(
        "Built a model\n• Wrote tests\nShipped it"
    )

    button(at, "Save changes").click().run()

    cv = saved(at)
    assert cv["contact"]["full_name"] == "Ayşe Y."
    assert cv["work_experience"][0]["end_date"] == "2024-01"
    assert cv["work_experience"][0]["bullet_points"] == [
        "Built a model",
        "Wrote tests",
        "Shipped it",
    ]
    expected = rich_cv()
    expected["contact"]["full_name"] = "Ayşe Y."
    expected["work_experience"][0]["end_date"] = "2024-01"
    expected["work_experience"][0]["bullet_points"] = ["Built a model", "Wrote tests", "Shipped it"]
    assert cv == expected  # everything else is untouched, and every key is still there


def test_after_saving_the_form_shows_the_saved_values_and_says_what_changed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = parsed_with(monkeypatch)
    at.text_input(key=key(at, "contact", "full_name")).set_value("Ayşe Y.")

    button(at, "Save changes").click().run()

    assert at.text_input(key=key(at, "contact", "full_name")).value == "Ayşe Y."
    assert "Saved. Changed: Contact." in texts(at.success)
    button(at, "Save changes").click().run()  # the message is shown once
    assert "Saved. Changed: Contact." not in texts(at.success)


def test_saving_without_a_change_says_so_and_changes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = parsed_with(monkeypatch)

    button(at, "Save changes").click().run()

    assert saved(at) == rich_cv() and "No changes to save." in texts(at.success)


def test_a_change_after_a_confirmation_asks_for_a_new_one(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)
    button(at, "Confirm & Continue").click().run()
    assert at.session_state[flow.CV_REVIEWED] is True
    at.text_input(key=key(at, "contact", "email")).set_value("new@b.co")

    button(at, "Save changes").click().run()

    assert at.session_state[flow.CV_REVIEWED] is False


def test_a_new_skill_a_removed_entry_and_a_new_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)
    at.checkbox(key=key(at, "languages", 0, "remove")).check()
    at.text_input(key=key(at, "languages", 1, "name")).set_value("German")  # the empty slot
    at.text_input(key=key(at, "languages", 1, "proficiency")).set_value("A2")
    at.text_input(key=key(at, "certifications", 1, "name")).set_value("New cert")

    button(at, "Save changes").click().run()

    cv = saved(at)
    assert cv["languages"] == [{"name": "German", "proficiency": "A2"}]
    assert [c["name"] for c in cv["certifications"]] == ["Cert", "New cert"]
    assert cv["certifications"][1] == {"name": "New cert", "issuer": None, "date": None}


def test_odd_dates_are_saved_with_a_warning_to_look_again(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)
    at.text_input(key=key(at, "education", 0, "end_date")).set_value("Spring 2023")

    button(at, "Save changes").click().run()

    assert saved(at)["education"][0]["end_date"] == "Spring 2023"
    warning = " ".join(texts(at.warning))
    assert "Worth a second look" in warning and "Spring 2023" in warning


# === a CV the backend would refuse is never saved ====================================


def test_an_entry_without_a_name_is_not_saved_and_the_old_cv_stays(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = parsed_with(monkeypatch)
    generation = at.session_state[flow.EDIT_GENERATION]
    for field in ("institution", "degree", "field_of_study"):
        at.text_input(key=key(at, "education", 0, field)).set_value("")

    button(at, "Save changes").click().run()

    assert saved(at) == rich_cv()
    assert at.session_state[flow.EDIT_GENERATION] == generation  # the typed text is still there
    message = " ".join(errors(at))
    assert "Your changes were not saved" in message
    assert "Education entry 1: fill in the institution or degree or field of study" in message


def test_confirm_does_not_go_on_when_the_cv_is_not_valid(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)
    at.text_input(key=key(at, "languages", 0, "name")).set_value("")

    button(at, "Confirm & Continue").click().run()

    assert at.session_state[flow.CV_REVIEWED] is False
    assert at.session_state[flow.GOTO_TAB] is None
    assert any("Language 1: fill in the language" in e for e in errors(at))
    assert saved(at) == rich_cv()


def test_a_text_that_is_too_long_is_refused_with_its_place(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)
    at.text_area(key=key(at, "work_experience", 0, "bullet_points")).set_value(
        "\n".join("point" for _ in range(60))
    )

    button(at, "Save changes").click().run()

    assert saved(at) == rich_cv()
    assert any("Work experience entry 1, what you did: at most 50 lines" in e for e in errors(at))


# === confirm and continue ============================================================


def test_confirm_saves_confirms_and_opens_the_job_tab(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)
    at.text_input(key=key(at, "contact", "phone")).set_value("+90 555 000 00 00")

    button(at, "Confirm & Continue").click().run()

    assert saved(at)["contact"]["phone"] == "+90 555 000 00 00"
    assert at.session_state[flow.CV_REVIEWED] is True
    assert at.session_state["main_tabs"] == "Job match"
    assert at.session_state[flow.GOTO_TAB] is None  # asked for once, not on every rerun
    assert any("Your CV is confirmed" in t for t in texts(at.success))
    assert any("Confirmed" in t for t in texts(at.tabs[REVIEW].markdown))


def test_confirm_without_any_change_still_continues(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)

    button(at, "Confirm & Continue").click().run()

    assert (
        at.session_state[flow.CV_REVIEWED] is True and at.session_state["main_tabs"] == "Job match"
    )
    assert saved(at) == rich_cv()


def test_the_job_tab_reminds_you_until_the_cv_is_confirmed(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)
    assert any("not confirmed your CV" in t for t in texts(at.tabs[2].info))

    button(at, "Confirm & Continue").click().run()

    assert not any("not confirmed your CV" in t for t in texts(at.tabs[2].info))


def test_the_analysis_uses_the_corrected_cv_and_the_old_result_is_marked_old(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, backend = parsed_with(monkeypatch)
    at.tabs[2].text_area[0].set_value(JOB_TEXT).run()
    button(at, "Analyze Match").click().run()
    assert backend.analyze_bodies[-1]["cv"] == rich_cv()

    at.text_input(key=key(at, "contact", "full_name")).set_value("Ayşe Y.")
    button(at, "Confirm & Continue").click().run()

    assert any("earlier CV" in t for t in texts(at.tabs[2].info))
    button(at, "Analyze Match").click().run()
    sent = backend.analyze_bodies[-1]["cv"]
    assert sent == saved(at) and sent["contact"]["full_name"] == "Ayşe Y."
    assert set(sent) == {
        "contact", "summary", "education", "work_experience", "skills",
        "projects", "certifications", "languages",
        "leadership_and_volunteering", "references",
    }  # fmt: skip


def test_a_new_parse_replaces_the_edits(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)
    at.text_input(key=key(at, "contact", "full_name")).set_value("Ayşe Y.")
    button(at, "Confirm & Continue").click().run()

    button(at, "Parse CV").click().run()

    assert saved(at) == rich_cv() and at.session_state[flow.CV_REVIEWED] is False
    assert at.text_input(key=key(at, "contact", "full_name")).value == "Ayşe Yılmaz"


def test_signing_out_clears_the_form(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = parsed_with(monkeypatch)
    at.text_input(key=key(at, "contact", "full_name")).set_value("Typed")

    next(b for b in at.sidebar.button if "Sign out" in b.label).click().run()

    assert at.session_state[flow.PARSED_CV] is None
    assert len(at.tabs) == 0 and not at.text_area  # the editor is not even drawn


def test_only_existing_entries_can_be_removed_not_the_empty_slot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = parsed_with(monkeypatch)

    remove_keys = [c.key for c in at.tabs[REVIEW].checkbox]

    assert key(at, "languages", 0, "remove") in remove_keys
    assert key(at, "languages", 1, "remove") not in remove_keys  # the empty "Add a ..." slot
    assert len(remove_keys) == 5  # one existing entry in each of the five sections
