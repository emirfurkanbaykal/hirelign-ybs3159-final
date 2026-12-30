"""The Job match tab, run by Streamlit's own test runner against a fake backend."""

import re
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from frontend import flow
from frontend.markdown import escape
from tests.frontend_helpers import (
    CV,
    JOB_TEXT,
    PDF,
    FakeBackend,
    analysis_body,
    error_body,
)
from tests.test_frontend_app import (  # noqa: F401  (settings_env is an autouse fixture)
    button,
    ready,
    settings_env,
    sign_in,
    start,
    texts,
)

GAP = {"requirement": "Kubernetes", "kind": "preferred", "closest": "Docker", "similarity": 0.6}


def job_area(at: AppTest) -> Any:
    """The text box for the posting: the only one in the Job match tab."""
    return at.tabs[2].text_area[0]


def with_cv(monkeypatch: pytest.MonkeyPatch, backend: FakeBackend | None = None) -> AppTest:
    """Signed in, a PDF chosen and parsed: the Job match tab is open for business."""
    at = ready(monkeypatch, backend)
    at.file_uploader[0].upload("cv.pdf", PDF, "application/pdf").run()
    button(at, "Parse CV").click().run()
    assert at.session_state[flow.PARSED_CV] == CV
    return at


def analyze(at: AppTest, text: str = JOB_TEXT) -> AppTest:
    job_area(at).set_value(text).run()
    return button(at, "Analyze Match").click().run()


def answering(
    monkeypatch: pytest.MonkeyPatch, answer: Callable[[], httpx2.Response]
) -> tuple[AppTest, FakeBackend]:
    backend = FakeBackend()
    backend.analyze_answer = answer
    return with_cv(monkeypatch, backend), backend


def ok(**kwargs: Any) -> Callable[[], httpx2.Response]:
    return lambda: httpx2.Response(200, json=analysis_body(**kwargs))


# === the form =========================================================================


def test_without_a_parsed_cv_the_form_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    at = ready(monkeypatch)  # signed in, but no CV parsed

    assert job_area(at).disabled
    assert button(at, "Analyze Match").disabled
    assert any("Parse your CV first" in t for t in texts(at.info))


def test_with_a_parsed_cv_there_is_a_text_area_for_the_posting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = with_cv(monkeypatch)

    area = job_area(at)
    assert area.label == "Paste the job description" and not area.disabled
    assert area.proto.max_chars == 15_000
    assert button(at, "Analyze Match").disabled  # nothing pasted yet
    assert not any("Parse your CV first" in t for t in texts(at.info))


def test_the_button_opens_with_a_usable_posting_only(monkeypatch: pytest.MonkeyPatch) -> None:
    at = with_cv(monkeypatch)

    job_area(at).set_value("too short").run()
    assert button(at, "Analyze Match").disabled

    job_area(at).set_value(JOB_TEXT).run()
    assert not button(at, "Analyze Match").disabled


def test_the_character_counter_follows_the_text(monkeypatch: pytest.MonkeyPatch) -> None:
    at = with_cv(monkeypatch)
    job_area(at).set_value("x" * 1234).run()
    assert any("1,234 / 15,000 characters" in t for t in texts(at.caption))


def test_the_limit_follows_the_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRONTEND_MAX_JOB_TEXT_CHARS", "500")
    from frontend.config import get_frontend_settings

    get_frontend_settings.cache_clear()
    at = with_cv(monkeypatch)
    assert job_area(at).proto.max_chars == 500


def test_a_signed_out_page_has_no_job_form_at_all(monkeypatch: pytest.MonkeyPatch) -> None:
    at = start(monkeypatch, FakeBackend())
    at.session_state[flow.PARSED_CV] = CV  # a CV is there, but nobody is signed in
    at.run()

    assert len(at.tabs) == 0 and len(at.text_area) == 0
    assert not [b for b in at.button if b.label == "Analyze Match"]
    assert any("session has ended" in t for t in texts(at.warning))


def test_an_account_that_has_not_accepted_the_policy_has_no_job_form_either(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = ready(monkeypatch, FakeBackend(accepted=False))
    at.session_state[flow.PARSED_CV] = CV
    at.run()

    assert len(at.tabs) == 0 and len(at.text_area) == 0
    assert not [b for b in at.button if b.label == "Analyze Match"]
    assert [b for b in at.button if b.label == "Accept and continue"]


def test_the_tabs_are_in_order_and_the_form_is_in_the_job_match_tab(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = with_cv(monkeypatch)

    assert [t.label for t in at.tabs] == [
        "Upload and parse",
        "Review and edit",
        "Job match",
        "Results",
    ]
    assert len(at.tabs[2].text_area) == 1 and len(at.tabs[0].text_area) == 0
    assert any(b.label == "Analyze Match" for b in at.tabs[2].button)
    assert any(b.label == "Parse CV" for b in at.tabs[0].button)


# === the request ======================================================================


def test_analyze_sends_the_parsed_cv_and_the_text_to_the_match_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = FakeBackend()
    at = with_cv(monkeypatch, backend)

    analyze(at)

    assert not at.exception
    assert backend.calls[-1] == ("POST", "/api/v1/match/analyze")
    # the sample posting is English and the choice is automatic: the language follows the posting
    assert backend.analyze_bodies == [{"cv": CV, "job_text": JOB_TEXT, "language": "en"}]


def test_the_chosen_language_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    at = with_cv(monkeypatch, backend)
    at.sidebar.selectbox[0].select("en").run()

    analyze(at)

    assert backend.analyze_bodies[0]["language"] == "en"


def test_the_language_choice_defaults_to_automatic(monkeypatch: pytest.MonkeyPatch) -> None:
    at = with_cv(monkeypatch)
    assert at.sidebar.selectbox[0].value == "auto"
    assert at.sidebar.selectbox[0].options == [
        "Automatic (the language of the job posting)",
        "Türkçe",
        "English",
    ]


def test_the_button_is_disabled_and_the_text_is_locked_while_the_call_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No second click, and no edit, can reach the backend while it is working."""
    seen: list[tuple[str, bool]] = []
    real_button, real_area = st.button, st.text_area

    def spy_button(label: str, *args: Any, **kwargs: Any) -> Any:
        seen.append((label, bool(kwargs.get("disabled"))))
        return real_button(label, *args, **kwargs)

    def spy_area(label: str, *args: Any, **kwargs: Any) -> Any:
        seen.append((label, bool(kwargs.get("disabled"))))
        return real_area(label, *args, **kwargs)

    backend = FakeBackend()
    at = with_cv(monkeypatch, backend)
    job_area(at).set_value(JOB_TEXT).run()
    drawn_disabled: list[bool] = []

    def during_the_call() -> httpx2.Response:
        # by the time the backend is asked, the page has drawn both widgets as disabled
        # (a failed assert here would be swallowed as a failed call: so it is recorded instead)
        drawn_disabled.append(
            ("Analyze Match", True) in seen and ("Paste the job description", True) in seen
        )
        return httpx2.Response(200, json=analysis_body())

    backend.analyze_answer = during_the_call
    button(at, "Analyze Match").click()
    monkeypatch.setattr(st, "button", spy_button)
    monkeypatch.setattr(st, "text_area", spy_area)
    at.run()

    assert not at.exception, at.exception
    assert drawn_disabled == [True]
    assert len(backend.analyze_bodies) == 1
    assert not button(at, "Analyze Match").disabled  # free again at the end
    assert not job_area(at).disabled


def test_a_page_that_loads_with_a_call_pending_makes_it_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = FakeBackend()
    at = with_cv(monkeypatch, backend)
    job_area(at).set_value(JOB_TEXT).run()
    at.session_state[flow.ANALYZING] = True

    at.run()
    at.run()  # a further rerun does not repeat it

    assert len(backend.analyze_bodies) == 1
    assert not flow.analysis_pending(at.session_state)  # type: ignore[arg-type]


# === the result =======================================================================


@pytest.mark.parametrize(
    ("score", "color", "label", "badge", "callout"),
    [
        (90, "GREEN", "Strong match", "green-badge", "success"),
        (70, "YELLOW", "Possible match", "orange-badge", "warning"),
        (40, "RED", "Poor match", "red-badge", "error"),
    ],
)
def test_each_band_looks_different_and_says_it_in_words(
    monkeypatch: pytest.MonkeyPatch, score: int, color: str, label: str, badge: str, callout: str
) -> None:
    at, _ = answering(monkeypatch, ok(score=score, color=color, message="The decision says so."))
    analyze(at)

    assert not at.exception
    assert dict((m.label, m.value) for m in at.metric)["Match score"] == f"{score} / 100"
    assert any(f":{badge}[" in m.value and label in m.value for m in at.markdown)
    assert not at.get("progress")  # a bar in the theme color would clash with the traffic light
    shown = {"success": at.success, "warning": at.warning, "error": at.error}[callout]
    assert any("The decision says so" in t for t in texts(shown))
    for other in {"success", "warning", "error"} - {callout}:
        assert not any(
            "The decision says so" in t
            for t in texts({"success": at.success, "warning": at.warning, "error": at.error}[other])
        )


def test_the_color_is_the_backends_even_when_the_number_alone_would_say_otherwise(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # an installation with its own limits: 50 is yellow there
    at, _ = answering(monkeypatch, ok(score=50, color="YELLOW"))
    analyze(at)
    assert any(":orange-badge[" in m.value for m in at.markdown)


def test_the_missing_skills_are_in_red_and_the_improvable_ones_in_yellow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = answering(
        monkeypatch,
        ok(score=40, color="RED", missing=["Docker", "C++"], improvable=["Kubernetes", "AWS"]),
    )
    analyze(at)

    red = [t for t in texts(at.error) if "Missing critical skills" in t]
    yellow = [t for t in texts(at.warning) if "Points to improve" in t]
    assert len(red) == 1 and len(yellow) == 1
    assert red[0] == "**Missing critical skills**\n\n- Docker\n- C\\+\\+"
    assert yellow[0] == "**Points to improve**\n\n- Kubernetes\n- AWS"


def test_nothing_missing_is_good_news_not_an_empty_box(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = answering(monkeypatch, ok())
    analyze(at)

    assert any("No critical skill is missing" in t for t in texts(at.success))
    assert any("Nothing to improve" in t for t in texts(at.success))
    assert not any("Missing critical skills" in t for t in texts(at.error))


def test_skills_from_a_posting_cannot_inject_markup(monkeypatch: pytest.MonkeyPatch) -> None:
    evil = ["![x](https://evil.example/p.png)", "[go](javascript:alert(1))", ":red[x] $y$ <b>"]
    at, _ = answering(monkeypatch, ok(score=40, color="RED", missing=evil, improvable=evil))
    analyze(at)

    bodies = [t for t in texts(at.error) + texts(at.warning) if "\n\n- " in t]
    assert len(bodies) == 2
    for body in bodies:
        for item in body.split("\n- ")[1:]:
            bare = re.sub(r"\\.", "", item)
            assert not set(bare) & set("[]()!<>:$"), item
    assert "- " + escape(evil[0]) in bodies[0]


def test_the_decision_message_and_the_rationale_are_shown_as_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = answering(monkeypatch, ok(message="**Apply** [now](http://evil.example)"))
    analyze(at)
    assert any(
        escape("**Apply** [now](http://evil.example)", limit=500) in t for t in texts(at.success)
    )


def test_the_next_step_follows_the_band(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = answering(monkeypatch, ok(score=40, color="RED"))
    analyze(at)
    assert any("Optimization is locked" in t for t in texts(at.caption))


def test_the_numbers_behind_the_score_are_shown_as_figures_not_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = answering(monkeypatch, ok(missing=["Docker"], improvable=["AWS"], gaps=[GAP]))
    analyze(at)

    metrics = dict((m.label, m.value) for m in at.metric)
    assert metrics["Required skills met"] == "3 of 4"
    assert metrics["Preferred skills met"] == "1 of 2"
    assert metrics["Experience"] == "4.5 of 3 years"
    assert "Closest things in your CV" in [e.label for e in at.expander]
    assert any(
        "Kubernetes" in t and "closest: Docker" in t and "60% similar" in t
        for t in texts(at.markdown)
    )
    # the only JSON on the page is the parsed CV (S6-1): the analysis is never dumped raw
    assert not any("scoring" in str(j.value) for j in at.json)


def test_a_result_without_an_explanation_is_still_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    body = analysis_body()
    body["scoring"]["breakdown"] = {"unknown": "shape"}
    at, _ = answering(monkeypatch, lambda: httpx2.Response(200, json=body))
    analyze(at)

    assert not at.exception
    assert "Match score" in [m.label for m in at.metric]
    assert "Required skills met" not in [m.label for m in at.metric]


# === what survives ====================================================================


def test_the_result_is_kept_in_the_session_state(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = answering(monkeypatch, ok())
    analyze(at)
    assert flow.match_results(at.session_state).score == 85  # type: ignore[union-attr,arg-type]


def test_the_result_survives_reruns_and_does_not_ask_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, backend = answering(monkeypatch, ok(score=70, color="YELLOW"))
    analyze(at)

    at.run()
    at.run()

    assert len(backend.analyze_bodies) == 1
    assert dict((m.label, m.value) for m in at.metric)["Match score"] == "70 / 100"


def test_submitting_a_posting_does_not_clear_the_cv_or_the_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = answering(monkeypatch, ok())
    analyze(at)

    assert at.session_state[flow.PARSED_CV] == CV
    assert at.session_state[flow.UPLOAD] is not None
    assert not button(at, "Parse CV").disabled  # the file is still there to parse again
    assert any(CV["personal"]["full_name"] in str(j.value) for j in at.json)  # type: ignore[index]


def test_a_changed_text_marks_the_shown_result_as_old(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = answering(monkeypatch, ok())
    analyze(at)
    assert not any("earlier CV, job text or language" in t for t in texts(at.info))

    job_area(at).set_value(JOB_TEXT + " Plus something new.").run()

    assert any("earlier CV, job text or language" in t for t in texts(at.info))
    assert dict((m.label, m.value) for m in at.metric)["Match score"] == "85 / 100"  # still shown


def test_a_changed_language_marks_the_result_as_old(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = answering(monkeypatch, ok())
    analyze(at)
    at.sidebar.selectbox[0].select("tr").run()  # the posting is English: this is a change
    assert any("earlier CV, job text or language" in t for t in texts(at.info))


def test_signing_out_removes_the_result_and_the_text(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = answering(monkeypatch, ok())
    analyze(at)

    next(b for b in at.sidebar.button if "Sign out" in b.label).click().run()

    assert at.session_state[flow.MATCH_RESULTS] is None
    assert "Match score" not in [m.label for m in at.metric]
    assert len(at.text_area) == 0  # the form is gone with the sign-in
    sign_in(at)
    at.session_state[flow.PARSED_CV] = CV
    at.run()
    assert job_area(at).value == ""  # a new text box: nothing of the old posting is left


# === failures are friendly ============================================================


@pytest.mark.parametrize(
    ("answer", "text"),
    [
        (
            lambda: httpx2.Response(422, json=error_body("The text is not a job posting.", "x")),
            "The text is not a job posting.",
        ),
        (
            lambda: httpx2.Response(500, json=error_body("Traceback: boom", "internal", "req-1")),
            "ran into a problem",
        ),
        (lambda: httpx2.Response(503, json=error_body("down", "llm")), "temporarily unavailable"),
        (lambda: httpx2.Response(200, json={"surprise": 1}), "does not understand"),
    ],
    ids=["422", "500", "503", "unreadable"],
)
def test_a_failed_analysis_is_one_friendly_error_and_nothing_is_lost(
    monkeypatch: pytest.MonkeyPatch, answer: Callable[[], httpx2.Response], text: str
) -> None:
    at, _ = answering(monkeypatch, answer)
    analyze(at)

    assert not at.exception
    errors = [t for t in texts(at.error) if text in t]
    assert len(errors) == 1
    assert not any("Traceback" in t or "boom" in t for t in texts(at.error))
    assert at.session_state[flow.PARSED_CV] == CV and at.session_state[flow.UPLOAD] is not None
    assert not button(at, "Analyze Match").disabled  # try again
    assert "Match score" not in [m.label for m in at.metric]


def test_a_backend_that_went_away_is_a_friendly_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse() -> httpx2.Response:
        raise httpx2.ConnectError("[Errno 111] Connection refused")

    at, _ = answering(monkeypatch, refuse)
    analyze(at)

    assert not at.exception
    assert any("Cannot reach the backend" in t for t in texts(at.error))
    assert not any("Errno" in t for t in texts(at.error))


def test_a_failed_retry_leaves_the_earlier_result_on_screen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, backend = answering(monkeypatch, ok(score=70, color="YELLOW"))
    analyze(at)
    backend.analyze_answer = lambda: httpx2.Response(503, json=error_body("down", "llm"))

    analyze(at, JOB_TEXT + " Edited.")

    assert any("temporarily unavailable" in t for t in texts(at.error))
    assert dict((m.label, m.value) for m in at.metric)["Match score"] == "70 / 100"


def test_an_error_goes_away_with_the_next_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    at, backend = answering(monkeypatch, lambda: httpx2.Response(500, json=error_body("x", "y")))
    analyze(at)
    assert any("ran into a problem" in t for t in texts(at.error))

    backend.analyze_answer = ok()
    button(at, "Analyze Match").click().run()

    assert not any("ran into a problem" in t for t in texts(at.error))
    assert "Match score" in [m.label for m in at.metric]


def test_a_session_that_ran_out_asks_to_sign_in_again_and_keeps_the_work(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, _ = answering(monkeypatch, lambda: httpx2.Response(401, json=error_body("x", "y")))
    analyze(at)

    assert any("session has ended" in t for t in texts(at.warning))
    assert at.session_state[flow.PARSED_CV] == CV
    assert at.session_state[flow.TOKEN] is None
