"""The page's client against the real API, over a real socket (only the model is scripted).

What the frontend sends is what the backend accepts, and what the backend answers is what the page
reads: login, consent, parse, analyze, with the real services, the real database and the real
traffic-light engine.
"""

import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI

from frontend import cv_edit
from frontend.client import BackendClient, BackendError
from tests.auth_helpers import PASSWORD
from tests.cv_upload_helpers import cv_pdf, make_upload_app
from tests.match_helpers import (
    FRONTEND_JOB_TEXT,
    GOOD_JOB_TEXT,
    YELLOW_JOB_TEXT,
    frontend_answer,
    make_match_app,
    model_answers,
    yellow_answer,
)


@contextmanager
def serve(app: FastAPI) -> Iterator[str]:
    """Run the application on a free port in a thread; give its address."""
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("the test server did not start")
        time.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(15)


def signed_in(url: str) -> tuple[BackendClient, str]:
    client = BackendClient(url, timeout=30)
    token = client.login("ayse", PASSWORD).access_token
    return client, token


def test_the_cv_the_page_gets_from_parse_is_accepted_by_analyze(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    upload = make_upload_app(tmp_path / "a", monkeypatch)
    with serve(upload.app) as url:
        client, token = signed_in(url)
        cv = client.parse_cv(token, cv_pdf())
    assert isinstance(cv, dict) and cv.get("work_experience") is not None

    match = make_match_app(tmp_path / "b", monkeypatch)
    with serve(match.app) as url:
        client, token = signed_in(url)
        result = client.analyze_match(token, cv, GOOD_JOB_TEXT, "en")

    assert 0 <= result.score <= 100
    assert result.color_code in {"RED", "YELLOW", "GREEN"}
    assert result.job["mandatory_skills"]  # the posting as read, kept whole for the next step


@pytest.mark.usefixtures("documented_formula")
@pytest.mark.parametrize(
    ("answer", "text", "band"),
    [
        (None, GOOD_JOB_TEXT, "GREEN"),
        (yellow_answer(), YELLOW_JOB_TEXT, "YELLOW"),
        (frontend_answer(), FRONTEND_JOB_TEXT, "RED"),
    ],
    ids=["green", "yellow", "red"],
)
def test_each_band_is_read_as_the_backend_decided_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    answer: dict[str, object] | None,
    text: str,
    band: str,
) -> None:
    from tests.match_helpers import cv_json

    match = make_match_app(tmp_path, monkeypatch, model_answers(job=answer))
    with serve(match.app) as url:
        client, token = signed_in(url)
        result = client.analyze_match(token, cv_json(), text, "en")

    assert result.color_code == band
    assert result.optimization_allowed is True  # a low score no longer locks the tailored CV
    assert result.user_message and result.rationale
    assert result.breakdown is not None
    if band == "RED":
        assert result.missing_critical_skills  # the list the page shows in red
    if band == "GREEN":
        assert result.score >= 80
    # the page's own mapping of the number agrees with the engine's decision
    from frontend.traffic import band_for_score

    assert band_for_score(result.score).code == band


def test_the_language_is_passed_on(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.match_helpers import cv_json

    match = make_match_app(tmp_path, monkeypatch)
    with serve(match.app) as url:
        client, token = signed_in(url)
        turkish = client.analyze_match(token, cv_json(), GOOD_JOB_TEXT, "tr")
        english = client.analyze_match(token, cv_json(), GOOD_JOB_TEXT, "en")
    assert turkish.user_message != english.user_message


def test_the_real_errors_become_friendly_messages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.match_helpers import cv_json

    match = make_match_app(tmp_path, monkeypatch)
    with serve(match.app) as url:
        client, token = signed_in(url)
        with pytest.raises(BackendError) as short:
            client.analyze_match(token, cv_json(), "tiny", "en")
        with pytest.raises(BackendError) as stale:
            client.analyze_match("not-a-token", cv_json(), GOOD_JOB_TEXT, "en")
        with pytest.raises(BackendError) as wrong:
            client.login("ayse", "a wrong password")

    assert short.value.kind == "rejected" and "too short" in short.value.user_message
    assert stale.value.kind == "unauthorized"
    assert wrong.value.user_message == "Incorrect username or password."


def test_an_account_that_has_not_accepted_the_policy_is_told_so_and_can_accept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.match_helpers import cv_json

    match = make_match_app(tmp_path, monkeypatch, consent=False)
    with serve(match.app) as url:
        client, token = signed_in(url)
        info = client.consent_status(token)
        assert info.consent_required
        with pytest.raises(BackendError) as refused:
            client.analyze_match(token, cv_json(), GOOD_JOB_TEXT, "en")
        accepted = client.accept_policy(
            token, info.active_policy_version, explicit_consent=True, abroad_transfer=True
        )
        result = client.analyze_match(token, cv_json(), GOOD_JOB_TEXT, "en")

    assert refused.value.kind == "consent_required"
    assert not accepted.consent_required
    assert result.score >= 0


def test_a_backend_that_is_down_is_a_friendly_message() -> None:
    # a port nobody listens on: Linux refuses at once, Windows may wait and time out instead
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    client = BackendClient(f"http://127.0.0.1:{port}", timeout=10)

    with pytest.raises(BackendError) as caught:
        client.login("ayse", PASSWORD)

    assert caught.value.kind in {"unreachable", "timeout"}
    message = caught.value.user_message
    assert message.endswith((".", "?")) and "Errno" not in message and "Traceback" not in message


def edited_like_a_person(cv: dict[str, object]) -> dict[str, object]:
    """A parsed CV, put through the form with real corrections, as the page does it."""
    edits = cv_edit.draft_from_cv(cv)
    edits["skills"] = {key: cv_edit.skill_rows(items) for key, items in edits["skills"].items()}
    edits["contact"]["full_name"] = "Ayşe Yılmaz (corrected)"
    edits["skills"]["technical_skills"].append({cv_edit.SKILL_COLUMN: "A Skill I Added"})
    edits["languages"].append({"name": "German", "proficiency": "A2"})
    for entry in edits["work_experience"]:
        entry["end_date"] = "2024-02"
        entry["bullet_points"] = "• First point\n- Second point"
    result = cv_edit.build_cv(edits)
    assert result.cv is not None, result.errors
    return result.cv


def test_a_cv_corrected_in_the_form_is_accepted_by_the_backend(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    upload = make_upload_app(tmp_path / "a", monkeypatch)
    with serve(upload.app) as url:
        client, token = signed_in(url)
        parsed = client.parse_cv(token, cv_pdf())

    untouched = cv_edit.build_cv(
        {**cv_edit.draft_from_cv(parsed), "skills": {
            key: cv_edit.skill_rows(items)
            for key, items in cv_edit.draft_from_cv(parsed)["skills"].items()
        }}
    ).cv  # fmt: skip
    corrected = edited_like_a_person(parsed)

    match = make_match_app(tmp_path / "b", monkeypatch)
    with serve(match.app) as url:
        client, token = signed_in(url)
        same = client.analyze_match(token, untouched or {}, GOOD_JOB_TEXT, "en")
        edited = client.analyze_match(token, corrected, GOOD_JOB_TEXT, "en")

    assert untouched == parsed  # nothing was typed: nothing changed
    assert 0 <= same.score <= 100 and 0 <= edited.score <= 100


def test_a_cv_of_the_wrong_shape_is_what_the_form_exists_to_prevent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    with serve(match.app) as url:
        client, token = signed_in(url)
        broken = {"contact": {"full_name": "A"}, "skills": ["python"]}  # a list, not a SkillSet
        with pytest.raises(BackendError) as refused:
            client.analyze_match(token, broken, GOOD_JOB_TEXT, "en")
        rebuilt = cv_edit.build_cv(cv_edit.draft_from_cv(broken)).cv
        assert rebuilt is not None
        accepted = client.analyze_match(token, rebuilt, GOOD_JOB_TEXT, "en")

    assert refused.value.kind == "rejected" and refused.value.status == 422
    assert 0 <= accepted.score <= 100  # the same CV, once it has the exact shape, is accepted


# === optimize and render (card S6-4) ===================================================


def test_the_page_reads_the_real_optimization_and_the_real_pdf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from frontend.optimize import compare_cvs
    from tests.match_helpers import COMPANY, cv_json
    from tests.pdf_engine import real_engine

    real_engine()  # skips where this machine cannot load WeasyPrint (no Pango)
    match = make_match_app(tmp_path, monkeypatch)
    original = cv_json()
    with serve(match.app) as url:
        client, token = signed_in(url)
        analysis = client.analyze_match(token, original, GOOD_JOB_TEXT, "en")
        result = client.optimize_match(token, original, analysis.job, "en", COMPANY)
        pdf = client.render_pdf(token, result.cv, "en")

    assert result.status == "optimized" and result.uplift is not None
    assert result.uplift.delta == result.uplift.optimized_score - result.uplift.original_score
    assert result.uplift.original_score == result.baseline_score == analysis.score
    assert result.letter is not None and result.letter.text and COMPANY in result.letter.text
    assert compare_cvs(original, result.cv).anything_changed
    assert pdf.startswith(b"%PDF-") and len(pdf) > 1000


def test_a_red_analysis_still_gets_a_tailored_cv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.match_helpers import cv_json

    match = make_match_app(tmp_path, monkeypatch, model_answers(job=frontend_answer()))
    with serve(match.app) as url:
        client, token = signed_in(url)
        analysis = client.analyze_match(token, cv_json(), FRONTEND_JOB_TEXT, "en")
        outcome = client.optimize_match(token, cv_json(), analysis.job, "en")

    assert analysis.color_code == "RED" and analysis.optimization_allowed is True
    assert outcome is not None


def test_the_real_renderer_refuses_a_cv_of_the_wrong_shape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    with serve(match.app) as url:
        client, token = signed_in(url)
        with pytest.raises(BackendError) as wrong:
            client.render_pdf(token, {"contact": 5}, "en")
        with pytest.raises(BackendError) as stale:
            client.render_pdf("not-a-token", {}, "en")

    assert wrong.value.kind == "rejected"
    assert stale.value.kind == "unauthorized"


# === deleting the account (card S6-5) ==================================================


def test_the_real_backend_deletes_the_account_and_the_token_stops_working(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    with serve(match.app) as url:
        client, token = signed_in(url)
        assert client.consent_status(token).consent_required is False

        client.delete_account(token)

        with pytest.raises(BackendError) as gone:
            client.consent_status(token)  # the account no longer exists
        with pytest.raises(BackendError) as again:
            client.login("ayse", "correct-horse-battery")  # and nor can it sign in

    assert gone.value.kind == "unauthorized"
    assert again.value.kind == "unauthorized"


def test_the_real_consent_endpoint_takes_what_the_page_sends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, consent=False)
    with serve(match.app) as url:
        client, token = signed_in(url)
        before = client.consent_status(token)
        after = client.accept_policy(
            token, before.active_policy_version, explicit_consent=True, abroad_transfer=True
        )

    assert before.consent_required is True
    assert after.consent_required is False
    assert after.accepted_policy_version == before.active_policy_version
