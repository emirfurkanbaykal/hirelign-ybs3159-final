"""The Results tab (S6-4), run by Streamlit's own test runner against a fake backend."""

from typing import Any, cast

import httpx2
import pytest
from streamlit.testing.v1 import AppTest

from frontend import flow
from tests.frontend_helpers import (
    CV,
    JOB_TEXT,
    LETTER_TEXT,
    ORIGINAL_BULLETS,
    PDF,
    PDF_OUT,
    FakeBackend,
    analysis_body,
    error_body,
    optimize_body,
)
from tests.test_frontend_app import button, ready, settings_env, texts  # noqa: F401

RESULTS = 3  # the position of the tab


def tab(at: AppTest) -> Any:
    return at.tabs[RESULTS]


def optimized_of(at: AppTest) -> Any:
    return flow.optimized(cast(flow.State, at.session_state))


def downloads(at: AppTest) -> list[Any]:
    return list(at.get("download_button"))


def go(
    monkeypatch: pytest.MonkeyPatch,
    backend: FakeBackend | None = None,
    *,
    cv: dict[str, Any] | None = None,
    analyzed: bool = True,
) -> tuple[AppTest, FakeBackend]:
    """Signed in, CV parsed (a CV with experience), a job analyzed: Results is open for business."""
    backend = backend or FakeBackend()
    answer = cv or {**CV, "work_experience": [_position(ORIGINAL_BULLETS)]}
    backend.parse_answer = lambda: httpx2.Response(200, json=answer)
    at = ready(monkeypatch, backend)
    at.file_uploader[0].upload("cv.pdf", PDF, "application/pdf").run()
    button(at, "Parse CV").click().run()
    if analyzed:
        at.tabs[2].text_area[0].set_value(JOB_TEXT).run()
        button(at, "Analyze Match").click().run()
        assert (
            not at.exception and flow.match_results(cast(flow.State, at.session_state)) is not None
        )
    return at, backend


def _position(bullets: list[str]) -> dict[str, Any]:
    return {"company": "Acme", "job_title": "Developer", "bullet_points": bullets}


def optimized_page(
    monkeypatch: pytest.MonkeyPatch, backend: FakeBackend | None = None
) -> tuple[AppTest, FakeBackend]:
    at, backend = go(monkeypatch, backend)
    button(at, "Optimize My CV").click().run()
    assert not at.exception and optimized_of(at) is not None
    return at, backend


# === before optimizing ================================================================


def test_the_tabs_end_with_results(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = go(monkeypatch)

    assert [t.label for t in at.tabs][-1] == "Results"


def test_without_an_analysis_there_is_nothing_to_optimize(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = go(monkeypatch, analyzed=False)

    assert any("Analyze a job first" in t for t in texts(tab(at).info))
    assert not [b for b in at.button if b.label == "Optimize My CV"]


def test_after_an_analysis_the_button_is_there_and_nothing_was_called(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, backend = go(monkeypatch)

    assert not button(at, "Optimize My CV").disabled
    assert backend.optimize_bodies == []  # looking at the tab costs nothing


def test_a_red_analysis_closes_the_door_with_a_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    backend.analyze_answer = lambda: httpx2.Response(
        200, json=analysis_body(10, "RED", message="This role is far away from your CV.")
    )

    at, _ = go(monkeypatch, backend)

    assert not [b for b in at.button if b.label == "Optimize My CV"]
    assert any("far away from your CV" in t for t in texts(tab(at).error))


def test_the_job_tab_leads_on_to_the_results(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = go(monkeypatch)

    button(at, "Continue to Results").click().run()

    assert not at.exception  # the destination is chosen by the page, without a second click


def test_signed_out_there_is_no_results_tab_at_all(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = go(monkeypatch)
    next(b for b in at.sidebar.button if "Sign out" in b.label).click().run()

    assert len(at.tabs) == 0
    assert not [b for b in at.button if b.label == "Optimize My CV"]


# === optimizing =======================================================================


def test_the_click_sends_the_cv_and_the_job_as_read(monkeypatch: pytest.MonkeyPatch) -> None:
    at, backend = go(monkeypatch)
    tab(at).text_input[0].set_value("Acme Corp")

    button(at, "Optimize My CV").click().run()

    (body,) = backend.optimize_bodies
    assert body["cv"] == at.session_state[flow.PARSED_CV]
    assert body["job"] == flow.match_results(cast(flow.State, at.session_state)).job  # type: ignore[union-attr]
    assert body["company_name"] == "Acme Corp"


def test_the_score_uplift_is_a_metric_from_65_to_90(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = optimized_page(monkeypatch)

    metrics = {m.label: (m.value, m.delta) for m in tab(at).metric}

    assert metrics["Score before"][0] == "65 / 100"
    assert metrics["Score after"] == ("90 / 100", "+25 points")


def test_the_before_and_after_bullets_are_side_by_side(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = optimized_page(monkeypatch)

    expander = next(e for e in tab(at).expander if "Developer" in e.label)
    columns = expander.columns
    before = "\n".join(texts(columns[0].markdown))
    after = "\n".join(texts(columns[1].markdown))

    assert all(b.replace("-", "\\-") in before or b in before for b in ORIGINAL_BULLETS)
    assert "FastAPI" in after and "pytest" in after
    assert "FastAPI" not in before


def test_an_unchanged_position_says_so_instead_of_two_equal_columns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = FakeBackend()
    backend.optimize_answer = lambda: httpx2.Response(
        200, json=optimize_body(bullets=ORIGINAL_BULLETS)
    )

    at, _ = optimized_page(monkeypatch, backend)

    assert any("No change here" in t for t in texts(tab(at).caption))


def test_the_original_cv_is_never_overwritten(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = go(monkeypatch)
    original = at.session_state[flow.PARSED_CV]

    button(at, "Optimize My CV").click().run()

    assert at.session_state[flow.PARSED_CV] == original
    assert optimized_of(at).cv != original
    assert original["work_experience"][0]["bullet_points"] == ORIGINAL_BULLETS


def test_the_spinner_text_is_the_one_of_the_card() -> None:
    from frontend import ui

    assert ui.SPINNER_TEXT == "Optimizing CV & Generating Cover Letter... This may take a minute."


def test_the_button_is_off_while_the_work_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    at, backend = go(monkeypatch)
    seen: dict[str, bool] = {}

    def slow() -> httpx2.Response:
        seen["state"] = bool(at.session_state[flow.OPTIMIZING])
        return httpx2.Response(200, json=optimize_body())

    backend.optimize_answer = slow

    button(at, "Optimize My CV").click().run()

    assert seen["state"] is True  # the flag was up while the backend was asked
    assert not at.session_state[flow.OPTIMIZING]
    assert len(backend.optimize_bodies) == 1


def test_other_widgets_do_not_trigger_the_heavy_call_again(monkeypatch: pytest.MonkeyPatch) -> None:
    at, backend = optimized_page(monkeypatch)

    tab(at).text_area[0].set_value("My own letter").run()
    button(at, "Prepare ATS PDF").click().run()
    at.tabs[0].run()

    assert len(backend.optimize_bodies) == 1


# === what goes wrong ==================================================================


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (503, error_body("x", "llm_unavailable"), "temporarily unavailable"),
        (422, error_body("Your score is too low.", "optimization_locked"), "too low"),
        (500, error_body("x", "internal"), "ran into a problem"),
    ],
)
def test_a_failed_optimization_is_a_message_and_the_button_stays(
    monkeypatch: pytest.MonkeyPatch, status: int, body: dict[str, Any], expected: str
) -> None:
    backend = FakeBackend()
    backend.optimize_answer = lambda: httpx2.Response(status, json=body)
    at, _ = go(monkeypatch, backend)

    button(at, "Optimize My CV").click().run()

    assert not at.exception
    assert any(expected in t for t in texts(tab(at).error))
    assert not button(at, "Optimize My CV").disabled


def test_a_slow_backend_is_a_friendly_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    at, backend = go(monkeypatch)

    def slow() -> httpx2.Response:
        raise httpx2.ReadTimeout("slow", request=httpx2.Request("POST", "http://x"))

    backend.optimize_answer = slow

    button(at, "Optimize My CV").click().run()

    assert not at.exception
    assert any("took too long" in t for t in texts(tab(at).error))


def test_a_fallback_keeps_the_original_and_warns(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    backend.optimize_answer = lambda: httpx2.Response(
        200, json=optimize_body(status="fallback", warning="We kept your original CV.")
    )

    at, _ = optimized_page(monkeypatch, backend)

    assert any("kept your original" in t for t in texts(tab(at).warning))
    assert not [m for m in tab(at).metric]  # no uplift was measured, so none is claimed
    assert any("No cover letter" in t for t in texts(tab(at).info))


def test_nothing_to_rewrite_is_said_plainly(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    backend.optimize_answer = lambda: httpx2.Response(200, json=optimize_body(status="unchanged"))

    at, _ = optimized_page(monkeypatch, backend)

    assert any("Nothing needed rewriting" in t for t in texts(tab(at).info))


# === the cover letter =================================================================


def test_the_letter_is_in_an_editable_text_area(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = optimized_page(monkeypatch)

    area = tab(at).text_area[0]

    assert area.value == LETTER_TEXT and not area.disabled
    assert area.label == "Edit the letter before you use it"


def test_an_edit_of_the_letter_survives_other_clicks(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = optimized_page(monkeypatch)

    tab(at).text_area[0].set_value("My own version of the letter").run()
    button(at, "Prepare ATS PDF").click().run()

    assert tab(at).text_area[0].value == "My own version of the letter"


def test_a_new_optimization_brings_a_fresh_letter(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = optimized_page(monkeypatch)
    tab(at).text_area[0].set_value("My own version").run()

    button(at, "Optimize My CV").click().run()

    assert tab(at).text_area[0].value == LETTER_TEXT


def test_the_letter_can_be_downloaded_with_the_edits(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = optimized_page(monkeypatch)
    tab(at).text_area[0].set_value("Edited letter").run()

    labels = [d.proto.label for d in downloads(at)]

    assert "Download cover letter (.txt)" in labels


def test_a_template_letter_comes_with_its_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    backend.optimize_answer = lambda: httpx2.Response(
        200, json=optimize_body(letter_status="fallback")
    )

    at, _ = optimized_page(monkeypatch, backend)

    assert any("plain template" in t for t in texts(tab(at).warning))
    assert tab(at).text_area[0].value == LETTER_TEXT


def test_an_unavailable_letter_has_no_text_box(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    backend.optimize_answer = lambda: httpx2.Response(
        200, json=optimize_body(letter_status="unavailable")
    )

    at, _ = optimized_page(monkeypatch, backend)

    assert not tab(at).text_area
    assert any("No cover letter" in t for t in texts(tab(at).info))


# === the PDF ==========================================================================


def test_the_pdf_is_not_made_until_it_is_asked_for(monkeypatch: pytest.MonkeyPatch) -> None:
    at, backend = optimized_page(monkeypatch)

    assert backend.render_bodies == []
    assert "Download ATS PDF" not in [d.proto.label for d in downloads(at)]


def test_preparing_the_pdf_offers_the_download_of_a_real_pdf(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, backend = optimized_page(monkeypatch)

    button(at, "Prepare ATS PDF").click().run()

    assert not at.exception
    assert "Download ATS PDF" in [d.proto.label for d in downloads(at)]
    assert at.session_state[flow.PDF_BYTES] == PDF_OUT
    assert backend.render_bodies[0]["cv"] == optimized_of(at).cv


def test_the_pdf_is_asked_for_once(monkeypatch: pytest.MonkeyPatch) -> None:
    at, backend = optimized_page(monkeypatch)
    button(at, "Prepare ATS PDF").click().run()

    tab(at).text_area[0].set_value("x").run()
    at.tabs[0].run()

    assert len(backend.render_bodies) == 1


def test_a_failed_render_is_a_message_and_the_button_stays(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, backend = optimized_page(monkeypatch)
    backend.render_answer = lambda: httpx2.Response(503, json=error_body("x", "pdf_unavailable"))

    button(at, "Prepare ATS PDF").click().run()

    assert not at.exception
    assert any("unavailable" in t for t in texts(tab(at).error))
    assert [b for b in at.button if b.label == "Prepare ATS PDF"]


# === staying in step with the CV ======================================================


def test_a_new_optimization_drops_the_pdf_of_the_old_one(monkeypatch: pytest.MonkeyPatch) -> None:
    at, backend = optimized_page(monkeypatch)
    button(at, "Prepare ATS PDF").click().run()
    backend.optimize_answer = lambda: httpx2.Response(
        200, json=optimize_body(bullets=["A new bullet"])
    )

    button(at, "Optimize My CV").click().run()

    assert [b for b in at.button if b.label == "Prepare ATS PDF"]


def test_a_changed_company_name_marks_the_result_as_old(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = optimized_page(monkeypatch)

    tab(at).text_input[0].set_value("Other Inc").run()

    assert any("earlier CV, job or company" in t for t in texts(tab(at).info))


def test_signing_out_clears_everything_of_the_results(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = optimized_page(monkeypatch)
    button(at, "Prepare ATS PDF").click().run()

    next(b for b in at.sidebar.button if "Sign out" in b.label).click().run()

    assert at.session_state[flow.OPTIMIZED] is None
    assert at.session_state[flow.PDF_BYTES] is None
    assert len(at.tabs) == 0 and not at.text_area


def test_text_from_the_backend_cannot_inject_markup(monkeypatch: pytest.MonkeyPatch) -> None:
    evil = "![x](http://evil.test/p.png) [a](http://evil.test) :red[boom]"
    backend = FakeBackend()
    body = optimize_body(bullets=[evil])
    body["outcome"]["uplift"]["message"] = evil
    body["outcome"]["cv"]["summary"] = evil
    backend.optimize_answer = lambda: httpx2.Response(200, json=body)

    at, _ = optimized_page(monkeypatch, backend)

    shown = texts(tab(at).markdown) + texts(tab(at).text)
    assert not any("![x](http" in t for t in shown)
    assert not any(t.count("[a](http") for t in shown)


def test_the_job_tab_leads_to_the_results_tab_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = go(monkeypatch)

    button(at, "Continue to Results").click().run()

    assert at.session_state["main_tabs"] == "Results"


def test_a_red_analysis_has_no_way_on_to_the_results(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    backend.analyze_answer = lambda: httpx2.Response(200, json=analysis_body(10, "RED"))

    at, _ = go(monkeypatch, backend)

    assert not [b for b in at.button if b.label == "Continue to Results"]


def test_a_lost_login_closes_the_results_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = go(monkeypatch)
    at.session_state[flow.TOKEN] = None

    at.run()

    assert len(at.tabs) == 0 and not [b for b in at.button if b.label == "Optimize My CV"]
    assert any("session has ended" in t for t in texts(at.warning))


def test_without_a_parsed_cv_nothing_can_be_optimized(monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = go(monkeypatch)
    at.session_state[flow.PARSED_CV] = None

    at.run()

    assert any("Analyze a job first" in t for t in texts(tab(at).info))
    assert not [b for b in at.button if b.label == "Optimize My CV"]


def test_a_fallback_shows_no_before_and_after(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    backend.optimize_answer = lambda: httpx2.Response(
        200, json=optimize_body(status="fallback", warning="We kept your original CV.")
    )

    at, _ = optimized_page(monkeypatch, backend)

    assert not [s for s in tab(at).subheader if s.value == "Before and after"]


def test_a_keyword_stuffing_warning_is_shown_only_when_there_is_stuffing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plain, _ = optimized_page(monkeypatch)
    assert not any("more often than a natural CV" in t for t in texts(tab(plain).warning))

    body = optimize_body()
    body["outcome"]["uplift"]["stuffing"] = {"detected": True, "keywords": [{}], "penalty": 3}
    backend = FakeBackend()
    backend.optimize_answer = lambda: httpx2.Response(200, json=body)
    stuffed, _ = optimized_page(monkeypatch, backend)

    assert any("more often than a natural CV" in t for t in texts(tab(stuffed).warning))


def test_the_summary_is_compared_only_when_it_changed(monkeypatch: pytest.MonkeyPatch) -> None:
    same = "Data scientist. Likes clean data."
    body = optimize_body()
    body["outcome"]["cv"]["summary"] = same
    backend = FakeBackend()
    backend.optimize_answer = lambda: httpx2.Response(200, json=body)
    cv = {**CV, "summary": same, "work_experience": [_position(ORIGINAL_BULLETS)]}

    at, _ = optimized_page_with(monkeypatch, backend, cv)

    assert not [e for e in tab(at).expander if e.label == "Professional summary"]


def test_a_changed_summary_is_compared(monkeypatch: pytest.MonkeyPatch) -> None:
    cv = {**CV, "summary": "Old summary.", "work_experience": [_position(ORIGINAL_BULLETS)]}

    at, _ = optimized_page_with(monkeypatch, FakeBackend(), cv)

    assert [e for e in tab(at).expander if e.label == "Professional summary"]


def optimized_page_with(
    monkeypatch: pytest.MonkeyPatch, backend: FakeBackend, cv: dict[str, Any]
) -> tuple[AppTest, FakeBackend]:
    at, backend = go(monkeypatch, backend, cv=cv)
    button(at, "Optimize My CV").click().run()
    assert not at.exception and optimized_of(at) is not None
    return at, backend
