"""The session logic of the page: what is kept across reruns, and what ends a session."""

import copy
from typing import Any

import httpx2
import pytest

from frontend import flow
from frontend.client import BackendError
from tests.frontend_helpers import (
    CV,
    PASSWORD,
    PDF,
    FakeBackend,
    analysis_body,
    client_for,
    error_body,
)

MB = 1024 * 1024
LIMIT = 5 * MB


class Clock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def fresh() -> flow.State:
    state: flow.State = {}
    flow.init_state(state)
    return state


def signed_in(
    backend: FakeBackend | None = None, clock: Clock | None = None
) -> tuple[flow.State, FakeBackend, Clock]:
    backend = backend or FakeBackend()
    clock = clock or Clock()
    state = fresh()
    flow.sign_in(state, client_for(backend), "Ada", PASSWORD, clock=clock)
    return state, backend, clock


# === the state starts empty and survives a rerun ======================================


def test_a_new_session_starts_empty_and_signed_out() -> None:
    state = fresh()
    assert flow.parsed_cv(state) is None and flow.current_upload(state) is None
    assert flow.consent(state) is None
    assert not flow.is_signed_in(state)
    assert not flow.can_parse(state)


def test_a_rerun_does_not_reset_what_is_already_there() -> None:
    state = fresh()
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    state[flow.PARSED_CV] = CV

    flow.init_state(state)  # the script runs again on every click

    assert flow.current_upload(state) is not None
    assert flow.parsed_cv(state) == CV


# === validation of the chosen file ====================================================


@pytest.mark.parametrize("name", ["cv.pdf", "CV.PDF", "my cv.final.Pdf", "çalışma özgeçmişi.pdf"])
def test_pdf_names_are_accepted(name: str) -> None:
    flow.validate_upload(name, PDF, LIMIT)


@pytest.mark.parametrize(
    "name", ["cv.docx", "cv.pdf.exe", "cv", "cv.png", "pdf", "cv.pdf.txt", ".pdf.zip", ""]
)
def test_only_the_pdf_extension_is_accepted(name: str) -> None:
    with pytest.raises(flow.UploadRejected, match="Only PDF"):
        flow.validate_upload(name, PDF, LIMIT)


def test_an_empty_file_is_refused() -> None:
    with pytest.raises(flow.UploadRejected, match="empty"):
        flow.validate_upload("cv.pdf", b"", LIMIT)


def test_the_size_limit_is_inclusive_and_the_message_names_both_sizes() -> None:
    data = PDF + b"0" * (LIMIT - len(PDF))
    assert len(data) == LIMIT
    flow.validate_upload("cv.pdf", data, LIMIT)  # exactly at the limit: fine

    with pytest.raises(flow.UploadRejected, match=r"5\.0 MB; the limit is 5 MB"):
        flow.validate_upload("cv.pdf", data + b"0", LIMIT)


def test_a_file_that_is_not_a_pdf_inside_is_refused() -> None:
    with pytest.raises(flow.UploadRejected, match="real PDF"):
        flow.validate_upload("cv.pdf", b"MZ\x90\x00 not a pdf", LIMIT)


def test_a_refused_file_is_not_kept() -> None:
    state = fresh()
    with pytest.raises(flow.UploadRejected):
        flow.store_upload(state, "cv.exe", PDF, LIMIT)
    assert flow.current_upload(state) is None


def test_the_same_file_twice_is_one_upload_and_a_new_file_replaces_it() -> None:
    state = fresh()
    first = flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    assert flow.store_upload(state, "cv.pdf", PDF, LIMIT) is first

    other = flow.store_upload(state, "new.pdf", PDF + b"x", LIMIT)

    assert other is not first and flow.current_upload(state) is other
    assert other.size == len(PDF) + 1 and other.fingerprint != first.fingerprint


def test_dropping_the_upload_forgets_the_bytes() -> None:
    state = fresh()
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    flow.drop_upload(state)
    assert flow.current_upload(state) is None


# === signing in =======================================================================


def test_signing_in_stores_the_token_and_looks_up_the_consent() -> None:
    state, backend, _ = signed_in()

    assert flow.is_signed_in(state, clock=Clock())
    assert backend.calls == [("POST", "/api/v1/auth/login"), ("GET", "/api/v1/consent/me")]
    info = flow.consent(state)
    assert info is not None and not info.consent_required


def test_nothing_can_be_parsed_without_consent() -> None:
    state, _, clock = signed_in(FakeBackend(accepted=False))
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)

    assert flow.needs_consent(state)
    assert not flow.can_parse(state, clock=clock)


def test_consent_that_is_not_known_yet_counts_as_missing() -> None:
    state, _, clock = signed_in()
    state[flow.CONSENT] = None
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    assert flow.needs_consent(state) and not flow.can_parse(state, clock=clock)


def test_accepting_the_policy_opens_parsing() -> None:
    backend = FakeBackend(accepted=False)
    state, _, clock = signed_in(backend)
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)

    flow.accept_policy(state, client_for(backend), explicit_consent=True, abroad_transfer=True)

    assert backend.accepted and not flow.needs_consent(state)
    assert flow.can_parse(state, clock=clock)


def test_parsing_needs_a_file_too() -> None:
    state, _, clock = signed_in()
    assert not flow.can_parse(state, clock=clock)
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    assert flow.can_parse(state, clock=clock)


@pytest.mark.parametrize(("user", "password"), [("", PASSWORD), ("  ", PASSWORD), ("ada", "")])
def test_empty_credentials_never_reach_the_backend(user: str, password: str) -> None:
    backend = FakeBackend()
    state = fresh()
    with pytest.raises(BackendError, match="Enter your username"):
        flow.sign_in(state, client_for(backend), user, password)
    assert backend.calls == []


def test_a_failed_login_leaves_the_session_as_it_was() -> None:
    state, backend, clock = signed_in()
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)

    with pytest.raises(BackendError):
        flow.sign_in(state, client_for(backend), "Ada", "a-wrong-password", clock=clock)

    assert flow.is_signed_in(state, clock=clock) and flow.current_upload(state) is not None


def test_the_password_is_never_kept_in_the_state() -> None:
    state, _, _ = signed_in()
    assert PASSWORD not in repr(state)


# === sessions end =====================================================================


def test_a_token_that_ran_out_ends_the_login_but_keeps_the_work() -> None:
    state, _, clock = signed_in()
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    state[flow.PARSED_CV] = CV

    clock.now += 3600  # exactly expires_in

    assert not flow.is_signed_in(state, clock=clock)
    assert state[flow.TOKEN] is None
    assert flow.current_upload(state) is not None and flow.parsed_cv(state) == CV


def test_a_token_is_good_until_the_last_second() -> None:
    state, _, clock = signed_in()
    clock.now += 3599
    assert flow.is_signed_in(state, clock=clock)


def test_the_same_account_signing_in_again_keeps_its_work() -> None:
    backend = FakeBackend()
    state, _, clock = signed_in(backend)
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    state[flow.PARSED_CV] = CV
    clock.now += 4000
    assert not flow.is_signed_in(state, clock=clock)

    flow.sign_in(state, client_for(backend), " ADA ", PASSWORD, clock=clock)

    assert flow.is_signed_in(state, clock=clock)
    assert flow.current_upload(state) is not None and flow.parsed_cv(state) == CV


def test_a_file_chosen_before_the_first_sign_in_is_kept() -> None:
    backend = FakeBackend()
    state = fresh()
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    generation = state[flow.UPLOADER_GENERATION]

    flow.sign_in(state, client_for(backend), "ada", PASSWORD)

    assert flow.current_upload(state) is not None
    assert state[flow.UPLOADER_GENERATION] == generation  # the file chooser keeps its file


def test_another_account_never_sees_what_the_first_left() -> None:
    backend = FakeBackend()
    state, _, clock = signed_in(backend)
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    state[flow.PARSED_CV] = CV
    state[flow.PARSED_FROM] = "cv.pdf"

    flow.sign_in(state, client_for(backend), "someone-else", PASSWORD, clock=clock)

    assert flow.current_upload(state) is None
    assert flow.parsed_cv(state) is None and state[flow.PARSED_FROM] is None


def test_signing_out_clears_everything_and_empties_the_file_chooser() -> None:
    state, _, clock = signed_in()
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    state[flow.PARSED_CV] = CV
    generation = state[flow.UPLOADER_GENERATION]

    flow.sign_out(state)

    assert not flow.is_signed_in(state, clock=clock)
    assert flow.current_upload(state) is None and flow.parsed_cv(state) is None
    assert flow.consent(state) is None and state[flow.ACCOUNT] is None
    assert state[flow.UPLOADER_GENERATION] == generation + 1  # a new key: the chooser is empty


# === parsing ==========================================================================


def test_a_parse_keeps_the_cv_and_where_it_came_from() -> None:
    state, backend, _ = signed_in()
    flow.store_upload(state, "my-cv.pdf", PDF, LIMIT)

    cv = flow.parse_upload(state, client_for(backend))

    assert cv == CV and flow.parsed_cv(state) == CV
    assert state[flow.PARSED_FROM] == "my-cv.pdf"
    assert PDF in backend.parse_bodies[0]


def test_the_parsed_cv_is_still_there_after_a_rerun() -> None:
    state, backend, _ = signed_in()
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    flow.parse_upload(state, client_for(backend))

    flow.init_state(state)
    flow.init_state(state)

    assert flow.parsed_cv(state) == CV
    assert flow.current_upload(state) is not None  # no new upload needed to parse again


def test_parsing_without_a_file_is_a_message() -> None:
    state, backend, _ = signed_in()
    with pytest.raises(BackendError, match="Choose a PDF"):
        flow.parse_upload(state, client_for(backend))


def test_parsing_without_signing_in_is_a_message_and_sends_nothing() -> None:
    backend = FakeBackend()
    state = fresh()
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    with pytest.raises(BackendError, match="sign in"):
        flow.parse_upload(state, client_for(backend))
    assert backend.calls == []


def test_a_failed_parse_keeps_the_earlier_result_and_the_file() -> None:
    state, backend, _ = signed_in()
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    flow.parse_upload(state, client_for(backend))
    backend.parse_answer = lambda: httpx2.Response(503, json=error_body("down", "llm"))

    with pytest.raises(BackendError):
        flow.parse_upload(state, client_for(backend))

    assert flow.parsed_cv(state) == CV and flow.current_upload(state) is not None


def test_a_401_while_parsing_ends_the_login_but_keeps_the_file() -> None:
    state, backend, clock = signed_in()
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    backend.parse_answer = lambda: httpx2.Response(401, json=error_body("no", "x"))

    with pytest.raises(BackendError) as caught:
        flow.parse_upload(state, client_for(backend))

    assert caught.value.kind == "unauthorized"
    assert not flow.is_signed_in(state, clock=clock)
    assert flow.current_upload(state) is not None


@pytest.mark.parametrize(
    ("status", "code"), [(403, "consent_required"), (409, "policy_version_mismatch")]
)
def test_a_consent_problem_while_parsing_makes_consent_unknown_again(
    status: int, code: str
) -> None:
    state, backend, clock = signed_in()
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    backend.parse_answer = lambda: httpx2.Response(status, json=error_body("x", code))

    with pytest.raises(BackendError):
        flow.parse_upload(state, client_for(backend))

    assert flow.consent(state) is None and flow.needs_consent(state)
    assert flow.is_signed_in(state, clock=clock)  # still logged in: only the consent is open


def test_a_backend_that_is_down_is_a_backend_error_and_changes_nothing() -> None:
    def down(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused")

    state, _, _ = signed_in()
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    with pytest.raises(BackendError) as caught:
        flow.parse_upload(state, client_for(down))
    assert caught.value.kind == "unreachable"
    assert flow.parsed_cv(state) is None


def test_the_consent_check_after_a_401_ends_the_login() -> None:
    state, backend, clock = signed_in()
    state[flow.TOKEN] = "stale"  # the backend does not know this one

    with pytest.raises(BackendError):
        flow.refresh_consent(state, client_for(backend))

    assert not flow.is_signed_in(state, clock=clock)


def test_a_failed_consent_lookup_at_sign_in_leaves_the_consent_unknown_not_stale() -> None:
    backend = FakeBackend()
    state, _, clock = signed_in(backend)
    assert not flow.needs_consent(state)  # accepted a moment ago
    state[flow.TOKEN] = None  # signed out of the token only, the consent entry is still there

    def consent_is_down(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/login"):
            return backend(request)
        return httpx2.Response(503, json=error_body("down", "x"))

    with pytest.raises(BackendError):
        flow.sign_in(state, client_for(consent_is_down), "ada", PASSWORD, clock=clock)

    assert flow.needs_consent(state)  # fails closed: nothing parses on an old answer


# === the job posting ==================================================================

JOB = "Senior Backend Developer. Python, FastAPI and PostgreSQL are required. Docker too."
BOUNDS = {"min_chars": 20, "max_chars": 15_000}


def with_cv(
    backend: FakeBackend | None = None,
) -> tuple[flow.State, FakeBackend, Clock]:
    state, backend, clock = signed_in(backend)
    state[flow.PARSED_CV] = CV
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    return state, backend, clock


def analyze(state: flow.State, backend: FakeBackend, text: str = JOB, language: str = "en") -> None:
    flow.request_analysis(state)
    flow.run_analysis(state, client_for(backend), text, language=language, **BOUNDS)


def test_a_posting_is_trimmed_and_checked_for_length() -> None:
    assert flow.validate_job_text("  " + JOB + "\n\n", **BOUNDS) == JOB
    flow.validate_job_text("x" * 20, **BOUNDS)  # exactly the minimum
    flow.validate_job_text("x" * 15_000, **BOUNDS)  # exactly the maximum


@pytest.mark.parametrize("text", ["", "   ", "short", "a b c d e", "x" * 19, "\n\t " * 50])
def test_a_posting_that_is_too_short_is_refused(text: str) -> None:
    with pytest.raises(flow.JobTextRejected, match="too short"):
        flow.validate_job_text(text, **BOUNDS)


def test_a_posting_that_is_too_long_is_refused_with_both_numbers() -> None:
    with pytest.raises(flow.JobTextRejected, match=r"15,000 characters \(15,001 pasted\)"):
        flow.validate_job_text("x" * 15_001, **BOUNDS)


def test_white_space_does_not_count_towards_the_minimum() -> None:
    with pytest.raises(flow.JobTextRejected):
        flow.validate_job_text("a " * 15, **BOUNDS)  # 15 letters, 29 characters
    flow.validate_job_text("a " * 20, **BOUNDS)


def test_an_analysis_needs_a_cv_a_posting_a_login_and_the_consent() -> None:
    state, backend, clock = with_cv()
    assert flow.can_analyze(state, JOB, clock=clock, **BOUNDS)
    assert not flow.can_analyze(state, "short", clock=clock, **BOUNDS)

    state[flow.PARSED_CV] = None
    assert not flow.can_analyze(state, JOB, clock=clock, **BOUNDS)  # no parsed CV

    state[flow.PARSED_CV] = CV
    state[flow.CONSENT] = None
    assert not flow.can_analyze(state, JOB, clock=clock, **BOUNDS)  # consent unknown

    clock.now += 99999
    assert not flow.can_analyze(fresh(), JOB, clock=clock, **BOUNDS)  # signed out


def test_the_uploaded_file_alone_is_not_enough_the_cv_must_have_been_parsed() -> None:
    state, _, clock = signed_in()
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    assert not flow.can_analyze(state, JOB, clock=clock, **BOUNDS)


def test_a_pending_analysis_blocks_a_second_one() -> None:
    state, _, clock = with_cv()
    flow.request_analysis(state)
    assert flow.analysis_pending(state)
    assert not flow.can_analyze(state, JOB, clock=clock, **BOUNDS)


def test_an_analysis_stores_the_result_for_the_rerun() -> None:
    state, backend, _ = with_cv()

    analyze(state, backend)

    result = flow.match_results(state)
    assert result is not None and result.score == 85 and result.color_code == "GREEN"
    assert (
        state[flow.MATCH_RESULTS] is result
    )  # the key the page reads: st.session_state.match_results
    assert flow.match_error(state) is None
    assert not flow.analysis_pending(state)
    flow.init_state(state)  # a rerun
    assert flow.match_results(state) is result


def test_submitting_a_posting_never_clears_the_cv_or_the_file() -> None:
    state, backend, _ = with_cv()
    upload = flow.current_upload(state)

    analyze(state, backend)

    assert flow.parsed_cv(state) == CV and flow.current_upload(state) is upload
    assert state[flow.PARSED_FROM] is None or isinstance(state[flow.PARSED_FROM], str)
    assert backend.analyze_bodies[0]["cv"] == CV  # and the CV is what was sent


@pytest.mark.parametrize(
    "answer",
    [
        lambda: httpx2.Response(422, json=error_body("Not a posting.", "invalid_job")),
        lambda: httpx2.Response(500, json=error_body("boom", "internal")),
        lambda: httpx2.Response(503, json=error_body("down", "llm")),
        lambda: httpx2.Response(200, json={"nonsense": True}),
    ],
    ids=["422", "500", "503", "unreadable"],
)
def test_a_failed_analysis_keeps_the_cv_the_file_and_the_earlier_result(answer: object) -> None:
    state, backend, _ = with_cv()
    analyze(state, backend)
    earlier = flow.match_results(state)
    backend.analyze_answer = answer  # type: ignore[assignment]

    analyze(state, backend, JOB + " Changed text.")

    assert flow.match_error(state)
    assert flow.match_results(state) is earlier
    assert flow.parsed_cv(state) == CV and flow.current_upload(state) is not None
    assert not flow.analysis_pending(state)  # the button is free again


def test_the_error_message_is_the_friendly_one_not_the_raw_body() -> None:
    state, backend, _ = with_cv()
    backend.analyze_answer = lambda: httpx2.Response(
        500, json=error_body("Traceback (most recent call last) key sk-1", "internal", "req-5")
    )
    analyze(state, backend)
    message = flow.match_error(state)
    assert message is not None and "req-5" in message
    assert "Traceback" not in message and "sk-1" not in message


def test_a_posting_that_is_too_short_never_reaches_the_backend() -> None:
    state, backend, _ = with_cv()
    analyze(state, backend, "tiny")
    assert backend.analyze_bodies == []
    assert flow.match_error(state) is not None and "too short" in flow.match_error(state)  # type: ignore[operator]
    assert not flow.analysis_pending(state)


def test_analysing_without_a_parsed_cv_is_a_message() -> None:
    state, backend, _ = signed_in()
    analyze(state, backend)
    assert flow.match_error(state) == "Parse your CV first."
    assert backend.analyze_bodies == []


def test_a_surprise_during_an_analysis_is_caught_and_the_flag_is_released() -> None:
    def boom(request: httpx2.Request) -> httpx2.Response:
        raise RuntimeError("secret detail")

    state, _, _ = with_cv()
    flow.request_analysis(state)
    flow.run_analysis(state, client_for(boom), JOB, language="en", **BOUNDS)

    assert flow.match_error(state) == "Something went wrong. Please try again."
    assert not flow.analysis_pending(state)


def test_a_401_during_an_analysis_ends_the_login_but_keeps_the_work() -> None:
    state, backend, clock = with_cv()
    backend.analyze_answer = lambda: httpx2.Response(401, json=error_body("no", "x"))

    analyze(state, backend)

    assert not flow.is_signed_in(state, clock=clock)
    assert flow.parsed_cv(state) == CV and flow.current_upload(state) is not None
    assert "sign in again" in (flow.match_error(state) or "")


def test_a_consent_problem_during_an_analysis_makes_consent_unknown() -> None:
    state, backend, _ = with_cv()
    backend.analyze_answer = lambda: httpx2.Response(403, json=error_body("x", "consent_required"))
    analyze(state, backend)
    assert flow.needs_consent(state) and flow.match_results(state) is None


def test_a_new_request_forgets_the_old_error_and_success_clears_it() -> None:
    state, backend, _ = with_cv()
    backend.analyze_answer = lambda: httpx2.Response(500, json=error_body("x", "y"))
    analyze(state, backend)
    assert flow.match_error(state)

    flow.request_analysis(state)
    assert flow.match_error(state) is None

    backend.analyze_answer = lambda: httpx2.Response(200, json=analysis_body())
    flow.run_analysis(state, client_for(backend), JOB, language="en", **BOUNDS)
    assert flow.match_error(state) is None and flow.match_results(state) is not None


def test_the_language_is_passed_and_defaults_to_turkish() -> None:
    state, backend, _ = with_cv()
    assert flow.result_language(state) == "tr"
    state[flow.RESULT_LANGUAGE] = "en"
    assert flow.result_language(state) == "en"
    state[flow.RESULT_LANGUAGE] = "de"
    assert flow.result_language(state) == "tr"  # unknown: the default

    analyze(state, backend, language="en")
    assert backend.analyze_bodies[0]["language"] == "en"


def test_the_result_knows_when_it_is_out_of_date() -> None:
    state, backend, _ = with_cv()
    assert not flow.match_is_current(state, JOB, "en")  # no result yet
    analyze(state, backend)

    assert flow.match_is_current(state, JOB, "en")
    assert flow.match_is_current(state, "  " + JOB + "\n", "en")  # only the edges differ
    assert not flow.match_is_current(state, JOB + " more", "en")  # other text
    assert not flow.match_is_current(state, JOB, "tr")  # other language
    state[flow.PARSED_CV] = {**CV, "skills": ["rust"]}
    assert not flow.match_is_current(state, JOB, "en")  # other CV
    state[flow.PARSED_CV] = None
    assert not flow.match_is_current(state, JOB, "en")


def test_the_fingerprint_depends_on_each_of_its_three_parts() -> None:
    base = flow.fingerprint(CV, JOB, "en")
    assert base == flow.fingerprint(CV, JOB, "en")
    assert base != flow.fingerprint({**CV, "x": 1}, JOB, "en")
    assert base != flow.fingerprint(CV, JOB + "!", "en")
    assert base != flow.fingerprint(CV, JOB, "tr")


def test_signing_out_clears_the_result_and_the_error_and_the_pending_flag() -> None:
    state, backend, _ = with_cv()
    analyze(state, backend)
    state[flow.MATCH_ERROR] = "x"
    state[flow.ANALYZING] = True

    flow.sign_out(state)

    assert flow.match_results(state) is None and flow.match_error(state) is None
    assert not flow.analysis_pending(state)
    assert state[flow.MATCH_FOR] is None


def test_another_account_does_not_see_the_earlier_result() -> None:
    state, backend, clock = with_cv()
    analyze(state, backend)

    flow.sign_in(state, client_for(backend), "someone-else", PASSWORD, clock=clock)

    assert flow.match_results(state) is None


def test_the_same_account_keeps_its_result_after_the_token_ran_out() -> None:
    state, backend, clock = with_cv()
    analyze(state, backend)
    clock.now += 4000
    assert not flow.is_signed_in(state, clock=clock)

    flow.sign_in(state, client_for(backend), "ada", PASSWORD, clock=clock)

    assert flow.match_results(state) is not None


def test_a_success_clears_an_error_left_by_an_earlier_attempt() -> None:
    state, backend, _ = with_cv()
    state[flow.MATCH_ERROR] = "an old message"  # no new request in between

    flow.run_analysis(state, client_for(backend), JOB, language="en", **BOUNDS)

    assert flow.match_error(state) is None


# === reviewing and correcting the parsed CV (S6-3) ====================================

CORRECTED = {
    "contact": {"full_name": "Ada Test"},
    "skills": {"technical_skills": ["python", "sql"]},
}


def parsed() -> flow.State:
    state, backend, _ = signed_in()
    flow.accept_policy(state, client_for(backend), explicit_consent=True, abroad_transfer=True)
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    flow.parse_upload(state, client_for(backend))
    return state


def test_a_new_session_has_not_reviewed_anything() -> None:
    state = fresh()

    assert not flow.cv_reviewed(state) and flow.edit_generation(state) == 0
    assert state[flow.GOTO_TAB] is None and flow.edit_feedback(state) is None


def test_a_fresh_parse_is_not_reviewed_and_starts_the_form_again() -> None:
    state = parsed()

    assert state[flow.PARSED_CV] == CV
    assert not flow.cv_reviewed(state)
    assert flow.edit_generation(state) == 1


def test_a_new_parse_after_a_review_asks_for_a_new_review() -> None:
    state = parsed()
    flow.confirm_review(state)
    backend = FakeBackend()
    flow.parse_upload(state, client_for(backend))

    assert not flow.cv_reviewed(state) and flow.edit_generation(state) == 2


def test_saving_replaces_the_parsed_cv_and_asks_for_a_new_confirmation() -> None:
    state = parsed()
    flow.confirm_review(state)

    changed = flow.save_cv_edits(state, CORRECTED)

    assert changed and state[flow.PARSED_CV] == CORRECTED
    assert not flow.cv_reviewed(state)


def test_the_saved_cv_is_a_copy_the_caller_cannot_change_later() -> None:
    state = parsed()
    corrected: dict[str, Any] = {
        "contact": {"full_name": "Ada"},
        "skills": {"technical_skills": ["python"]},
    }

    flow.save_cv_edits(state, corrected)
    corrected["contact"]["full_name"] = "Mallory"
    corrected["skills"]["technical_skills"].append("injected")

    assert state[flow.PARSED_CV]["contact"]["full_name"] == "Ada"
    assert state[flow.PARSED_CV]["skills"]["technical_skills"] == ["python"]


def test_saving_the_same_cv_changes_nothing_and_keeps_the_confirmation() -> None:
    state = parsed()
    flow.confirm_review(state)
    before = state[flow.PARSED_CV]

    changed = flow.save_cv_edits(state, dict(before))

    assert not changed and flow.cv_reviewed(state) and state[flow.PARSED_CV] == before


def test_every_save_starts_the_form_again_from_the_saved_cv() -> None:
    state = parsed()
    first = flow.edit_generation(state)

    flow.save_cv_edits(state, dict(state[flow.PARSED_CV]))  # even without a change
    flow.save_cv_edits(state, CORRECTED)

    assert flow.edit_generation(state) == first + 2


def test_saving_without_a_parsed_cv_is_refused() -> None:
    state = fresh()

    with pytest.raises(BackendError):
        flow.save_cv_edits(state, CORRECTED)
    assert state[flow.PARSED_CV] is None


def test_discarding_keeps_the_saved_cv_and_starts_the_form_again() -> None:
    state = parsed()
    before, generation = state[flow.PARSED_CV], flow.edit_generation(state)

    flow.discard_edits(state)

    assert state[flow.PARSED_CV] == before and flow.edit_generation(state) == generation + 1


def test_confirming_marks_the_cv_and_asks_for_the_job_tab() -> None:
    state = parsed()

    flow.confirm_review(state)

    assert flow.cv_reviewed(state) and state[flow.GOTO_TAB] == "Job match"


def test_confirming_without_a_cv_is_refused() -> None:
    state = fresh()

    with pytest.raises(BackendError):
        flow.confirm_review(state)
    assert not flow.cv_reviewed(state) and state[flow.GOTO_TAB] is None


def test_the_tab_names_are_the_ones_the_page_shows() -> None:
    assert (flow.TAB_UPLOAD, flow.TAB_REVIEW, flow.TAB_MATCH) == (
        "Upload and parse",
        "Review and edit",
        "Job match",
    )


def test_feedback_is_shown_once() -> None:
    state = fresh()

    flow.tell_after_save(state, "Saved.", ["check a date"])

    assert flow.edit_feedback(state) == {"message": "Saved.", "warnings": ["check a date"]}
    assert flow.edit_feedback(state) is None


def test_signing_out_forgets_the_edits_and_never_reuses_a_form() -> None:
    state = parsed()
    flow.save_cv_edits(state, CORRECTED)
    flow.confirm_review(state)
    flow.tell_after_save(state, "Saved.", [])
    generation = flow.edit_generation(state)

    flow.sign_out(state)

    assert state[flow.PARSED_CV] is None and not flow.cv_reviewed(state)
    assert state[flow.GOTO_TAB] is None and flow.edit_feedback(state) is None
    assert flow.edit_generation(state) == generation + 1  # old form keys are never used again


@pytest.mark.parametrize("value", [True, "2", None, 1.5])
def test_a_garbled_generation_counts_as_zero(value: object) -> None:
    state = fresh()
    state[flow.EDIT_GENERATION] = value

    assert flow.edit_generation(state) == 0


def test_only_true_counts_as_reviewed() -> None:
    state = fresh()
    for value in (1, "yes", [1]):
        state[flow.CV_REVIEWED] = value
        assert not flow.cv_reviewed(state)
    state[flow.CV_REVIEWED] = True
    assert flow.cv_reviewed(state)


def test_a_new_parse_forgets_a_message_left_from_an_earlier_save() -> None:
    state, backend, _ = signed_in()
    flow.store_upload(state, "cv.pdf", PDF, LIMIT)
    state[flow.EDIT_FEEDBACK] = {"message": "Saved. Changed: Contact.", "warnings": []}

    flow.parse_upload(state, client_for(backend))

    assert state[flow.EDIT_FEEDBACK] is None


# === optimizing, the cover letter and the PDF (card S6-4) =============================

from frontend.optimize import OptimizeResult  # noqa: E402
from tests.frontend_helpers import PDF_OUT, optimize_body  # noqa: E402


def analyzed(backend: FakeBackend | None = None) -> tuple[flow.State, FakeBackend]:
    state, backend, _ = with_cv(backend)
    state[flow.TOKEN_EXPIRES_AT] = 4_000_000_000.0  # the checks below use the real clock
    analyze(state, backend)
    assert flow.match_error(state) is None
    return state, backend


def optimize(state: flow.State, backend: FakeBackend) -> None:
    flow.request_optimization(state)
    flow.run_optimization(state, client_for(backend))


def test_optimizing_needs_an_analysis_that_allows_it() -> None:
    state, _, _ = with_cv()
    assert not flow.can_optimize(state)  # no analysis yet

    state, _ = analyzed()
    assert flow.can_optimize(state)

    state, _ = analyzed(_backend_with(analysis_body(20, "RED", message="Too low.")))
    assert not flow.can_optimize(state)  # red: not allowed


def _backend_with(body: dict[str, Any]) -> FakeBackend:
    backend = FakeBackend()
    backend.analyze_answer = lambda: httpx2.Response(200, json=body)
    return backend


def test_a_yellow_analysis_may_be_optimized() -> None:
    state, _ = analyzed(_backend_with(analysis_body(60, "YELLOW")))
    assert flow.can_optimize(state)


def test_optimizing_needs_a_login_and_the_policy() -> None:
    state, _ = analyzed()
    state[flow.TOKEN] = None
    assert not flow.can_optimize(state)

    state, _ = analyzed()
    assert flow.can_optimize(state)
    state[flow.CONSENT] = None  # unknown again: the policy must be accepted first
    assert not flow.can_optimize(state)


def test_the_optimization_is_kept_beside_the_original_cv() -> None:
    state, backend = analyzed()
    original = copy.deepcopy(flow.parsed_cv(state))

    optimize(state, backend)

    result = flow.optimized(state)
    assert isinstance(result, OptimizeResult) and result.uplift is not None
    assert flow.parsed_cv(state) == original  # the original is never overwritten
    assert result.cv != original
    assert flow.optimize_error(state) is None and not flow.optimizing(state)


def test_the_request_carries_the_job_as_read_the_language_and_the_company() -> None:
    state, backend = analyzed()
    state[flow.COMPANY_NAME] = "  Acme  "

    optimize(state, backend)

    body = backend.optimize_bodies[0]
    assert body["cv"] == CV
    assert body["job"] == flow.match_results(state).job  # type: ignore[union-attr]
    assert body["language"] == flow.result_language(state)
    assert body["company_name"] == "Acme"


def test_while_it_runs_the_button_is_off() -> None:
    state, _ = analyzed()
    flow.request_optimization(state)

    assert flow.optimizing(state) and not flow.can_optimize(state)


def test_a_failed_optimization_is_a_message_and_keeps_the_earlier_result() -> None:
    state, backend = analyzed()
    optimize(state, backend)
    earlier = flow.optimized(state)
    backend.optimize_answer = lambda: httpx2.Response(
        503, json=error_body("down", "llm_unavailable")
    )

    optimize(state, backend)

    assert flow.optimized(state) is earlier
    assert flow.optimize_error(state) and "unavailable" in (flow.optimize_error(state) or "")
    assert not flow.optimizing(state)


def test_a_surprise_during_optimization_is_a_message_and_never_leaks() -> None:
    state, _ = analyzed()

    def boom(request: httpx2.Request) -> httpx2.Response:
        raise RuntimeError("secret detail sk-123")

    flow.request_optimization(state)
    flow.run_optimization(state, client_for(boom))

    assert flow.optimize_error(state) == "Something went wrong. Please try again."
    assert not flow.optimizing(state)


def test_an_expired_login_during_optimization_ends_the_login() -> None:
    state, backend = analyzed()
    backend.optimize_answer = lambda: httpx2.Response(401, json=error_body("no", "x"))

    optimize(state, backend)

    assert not flow.is_signed_in(state) and flow.parsed_cv(state) == CV


def test_optimizing_without_an_analysis_is_a_message() -> None:
    state, backend, _ = with_cv()

    optimize(state, backend)

    assert flow.optimize_error(state) == "Analyze a job first."
    assert backend.optimize_bodies == []


def test_the_result_is_current_until_the_cv_the_company_or_the_job_changes() -> None:
    state, backend = analyzed()
    assert not flow.optimization_is_current(state)  # nothing yet
    optimize(state, backend)
    assert flow.optimization_is_current(state)

    state[flow.COMPANY_NAME] = "Other Inc"
    assert not flow.optimization_is_current(state)
    state[flow.COMPANY_NAME] = ""
    assert flow.optimization_is_current(state)

    state[flow.PARSED_CV] = {**CV, "skills": ["go"]}
    assert not flow.optimization_is_current(state)


def test_the_pdf_is_made_once_and_kept() -> None:
    state, backend = analyzed()
    optimize(state, backend)
    assert flow.pdf_bytes(state) is None

    first = flow.make_pdf(state, client_for(backend))
    second = flow.make_pdf(state, client_for(backend))

    assert first == PDF_OUT == second == flow.pdf_bytes(state)
    assert len(backend.render_bodies) == 1  # not asked again
    assert backend.render_bodies[0]["cv"] == flow.optimized(state).cv  # type: ignore[union-attr]


def test_the_pdf_is_of_the_optimized_cv_not_the_original() -> None:
    state, backend = analyzed()
    optimize(state, backend)

    flow.make_pdf(state, client_for(backend))

    assert backend.render_bodies[0]["cv"] != CV


def test_a_pdf_of_an_earlier_optimization_is_not_offered_for_a_new_one() -> None:
    state, backend = analyzed()
    optimize(state, backend)
    flow.make_pdf(state, client_for(backend))
    backend.optimize_answer = lambda: httpx2.Response(
        200, json=optimize_body(bullets=["A different bullet"])
    )

    optimize(state, backend)

    assert flow.pdf_bytes(state) is None


def test_a_pdf_whose_cv_no_longer_matches_is_not_offered() -> None:
    state, backend = analyzed()
    optimize(state, backend)
    flow.make_pdf(state, client_for(backend))
    state[flow.PDF_FOR] = "something else"

    assert flow.pdf_bytes(state) is None


def test_a_failed_render_is_a_message_and_no_pdf() -> None:
    state, backend = analyzed()
    optimize(state, backend)
    backend.render_answer = lambda: httpx2.Response(503, json=error_body("engine", "x"))

    assert flow.make_pdf(state, client_for(backend)) is None

    assert flow.pdf_error(state) and flow.pdf_bytes(state) is None


def test_a_surprise_during_the_render_is_a_message() -> None:
    state, backend = analyzed()
    optimize(state, backend)

    def boom(request: httpx2.Request) -> httpx2.Response:
        raise RuntimeError("secret")

    assert flow.make_pdf(state, client_for(boom)) is None
    assert flow.pdf_error(state) == "Something went wrong. Please try again."


def test_a_pdf_needs_an_optimized_cv() -> None:
    state, backend = analyzed()

    assert flow.make_pdf(state, client_for(backend)) is None

    assert flow.pdf_error(state) == "Optimize your CV first." and backend.render_bodies == []


def test_a_new_parse_forgets_the_optimization() -> None:
    state, backend = analyzed()
    optimize(state, backend)
    flow.make_pdf(state, client_for(backend))
    generation = flow.optimize_generation(state)

    flow.parse_upload(state, client_for(backend))

    assert flow.optimized(state) is None and flow.pdf_bytes(state) is None
    assert flow.optimize_generation(state) > generation


def test_signing_out_forgets_the_optimization_the_letter_and_the_pdf() -> None:
    state, backend = analyzed()
    optimize(state, backend)
    flow.make_pdf(state, client_for(backend))
    generation = flow.optimize_generation(state)

    flow.sign_out(state)

    assert flow.optimized(state) is None and flow.pdf_bytes(state) is None
    assert flow.company_name(state) is None
    assert flow.optimize_generation(state) > generation


def test_a_successful_optimization_starts_the_letter_box_afresh() -> None:
    state, backend = analyzed()
    optimize(state, backend)
    first = flow.optimize_generation(state)

    optimize(state, backend)

    assert flow.optimize_generation(state) > first


def test_the_company_name_is_trimmed_and_blank_means_none() -> None:
    state = fresh()
    for value, expected in [("  Acme ", "Acme"), ("   ", None), ("", None), (5, None)]:
        state[flow.COMPANY_NAME] = value
        assert flow.company_name(state) == expected


def test_nothing_is_optimized_without_a_parsed_cv() -> None:
    state, _ = analyzed()
    state[flow.PARSED_CV] = None

    assert not flow.can_optimize(state)


def test_a_different_job_makes_the_result_old() -> None:
    state, backend = analyzed()
    optimize(state, backend)
    result = flow.match_results(state)
    assert result is not None

    from dataclasses import replace

    state[flow.MATCH_RESULTS] = replace(result, job={"job_title": "Something else"})

    assert not flow.optimization_is_current(state)


def test_a_fingerprint_without_a_result_is_not_current() -> None:
    state, backend = analyzed()
    optimize(state, backend)
    state[flow.OPTIMIZED] = None  # the fingerprint is still there

    assert not flow.optimization_is_current(state)


def test_a_new_request_clears_the_old_error() -> None:
    state, _ = analyzed()
    state[flow.OPTIMIZE_ERROR] = "an old problem"

    flow.request_optimization(state)

    assert flow.optimize_error(state) is None


def test_a_new_optimization_clears_an_old_pdf_error() -> None:
    state, backend = analyzed()
    optimize(state, backend)
    state[flow.PDF_ERROR] = "an old problem"

    optimize(state, backend)

    assert flow.pdf_error(state) is None


def test_a_made_pdf_clears_an_old_pdf_error() -> None:
    state, backend = analyzed()
    optimize(state, backend)
    state[flow.PDF_ERROR] = "an old problem"

    flow.make_pdf(state, client_for(backend))

    assert flow.pdf_error(state) is None


def test_forgetting_the_optimization_clears_the_pdf_error_too() -> None:
    state, backend = analyzed()
    optimize(state, backend)
    state[flow.PDF_ERROR] = "an old problem"

    flow.forget_optimization(state)

    assert flow.pdf_error(state) is None and flow.optimize_error(state) is None


def test_a_pdf_without_an_optimization_is_never_offered() -> None:
    state, backend = analyzed()
    optimize(state, backend)
    flow.make_pdf(state, client_for(backend))
    state[flow.OPTIMIZED] = None

    assert flow.pdf_bytes(state) is None


@pytest.mark.parametrize("value", [True, False, "3", None, 2.5])
def test_the_letter_generation_is_a_whole_number_or_zero(value: Any) -> None:
    state = fresh()
    state[flow.OPTIMIZE_GENERATION] = value

    assert flow.optimize_generation(state) == 0


# === the gate and the deletion (card S6-5) ============================================


def consented(
    backend: FakeBackend | None = None,
) -> tuple[flow.State, FakeBackend]:
    state, backend, _ = with_cv(backend)
    state[flow.TOKEN_EXPIRES_AT] = 4_000_000_000.0  # the checks use the real clock
    return state, backend


def test_the_gate_is_shut_until_signed_in_and_agreed() -> None:
    assert flow.gate(fresh()) == flow.GATE_SIGN_IN

    state, backend = consented(FakeBackend(accepted=False))
    assert flow.gate(state) == flow.GATE_CONSENT

    flow.accept_policy(state, client_for(backend), explicit_consent=True, abroad_transfer=True)
    assert flow.gate(state) == flow.GATE_OPEN


def test_an_unreadable_standing_keeps_the_gate_shut() -> None:
    state, _ = consented()
    state[flow.CONSENT] = None

    assert flow.gate(state) == flow.GATE_UNKNOWN


def test_a_policy_that_changed_closes_the_gate_again() -> None:
    state, backend = consented()
    assert flow.gate(state) == flow.GATE_OPEN

    backend.accepted = False
    flow.refresh_consent(state, client_for(backend))

    assert flow.gate(state) == flow.GATE_CONSENT


def test_an_expired_login_closes_the_gate() -> None:
    state, _ = consented()
    state[flow.TOKEN_EXPIRES_AT] = 1.0

    assert flow.gate(state) == flow.GATE_SIGN_IN


def test_one_action_never_deletes() -> None:
    state, backend = consented()

    with pytest.raises(BackendError, match="Confirm"):
        flow.delete_account(state, client_for(backend))

    assert backend.deletes == 0 and flow.parsed_cv(state) == CV and flow.is_signed_in(state)


def test_arming_sends_nothing_and_cancelling_disarms() -> None:
    state, backend = consented()

    flow.arm_delete(state)
    assert flow.delete_armed(state) and backend.deletes == 0

    flow.cancel_delete(state)
    assert not flow.delete_armed(state)
    with pytest.raises(BackendError):
        flow.delete_account(state, client_for(backend))
    assert backend.deletes == 0


def test_a_confirmed_deletion_calls_the_backend_once_and_forgets_everything() -> None:
    state, backend = analyzed()
    optimize(state, backend)
    flow.make_pdf(state, client_for(backend))
    state[flow.COMPANY_NAME] = "Acme"
    flow.arm_delete(state)

    flow.delete_account(state, client_for(backend))

    assert backend.deletes == 1
    assert flow.gate(state) == flow.GATE_SIGN_IN
    for key in (
        flow.TOKEN,
        flow.ACCOUNT,
        flow.CONSENT,
        flow.UPLOAD,
        flow.PARSED_CV,
        flow.MATCH_RESULTS,
        flow.OPTIMIZED,
        flow.PDF_BYTES,
    ):
        assert state[key] is None, key
    assert flow.company_name(state) is None and not flow.delete_armed(state)


def test_a_deletion_leaves_no_trace_of_the_work_anywhere_in_the_state() -> None:
    state, backend = analyzed()
    optimize(state, backend)
    flow.arm_delete(state)

    flow.delete_account(state, client_for(backend))

    leftovers = {k: v for k, v in state.items() if v not in (None, False, 0, 0.0, "")}
    # The references choice is back at its default (on): a starting value, not a trace of the work.
    assert leftovers.pop(flow.INCLUDE_REFERENCES) is True
    assert leftovers.pop(flow.REFERENCES_BOX) is True
    assert set(leftovers) <= {
        flow.UPLOADER_GENERATION,
        flow.EDIT_GENERATION,
        flow.OPTIMIZE_GENERATION,
        flow.RESULT_LANGUAGE,
        flow.DELETED_NOTICE,
    }, leftovers


def test_the_generations_move_on_so_no_typed_text_comes_back() -> None:
    state, backend = consented()
    before = [
        state[k] for k in (flow.UPLOADER_GENERATION, flow.EDIT_GENERATION, flow.OPTIMIZE_GENERATION)
    ]
    flow.arm_delete(state)

    flow.delete_account(state, client_for(backend))

    after = [
        state[k] for k in (flow.UPLOADER_GENERATION, flow.EDIT_GENERATION, flow.OPTIMIZE_GENERATION)
    ]
    assert all(a > b for a, b in zip(after, before, strict=True))


def test_a_failed_deletion_clears_nothing_and_disarms() -> None:
    state, backend = consented()
    backend.delete_answer = lambda: httpx2.Response(500, json=error_body("x", "internal"))
    flow.arm_delete(state)

    with pytest.raises(BackendError):
        flow.delete_account(state, client_for(backend))

    assert flow.parsed_cv(state) == CV and flow.is_signed_in(state)
    assert not flow.delete_armed(state)  # the next attempt needs the two actions again
    assert flow.take_deleted_notice(state) is False
    with pytest.raises(BackendError, match="Confirm"):
        flow.delete_account(state, client_for(backend))
    assert backend.deletes == 1


def test_a_deletion_with_an_expired_login_ends_the_login_and_keeps_the_work() -> None:
    state, backend = consented()
    backend.delete_answer = lambda: httpx2.Response(401, json=error_body("x", "y"))
    flow.arm_delete(state)

    with pytest.raises(BackendError):
        flow.delete_account(state, client_for(backend))

    assert state[flow.TOKEN] is None and flow.parsed_cv(state) == CV


def test_the_deleted_notice_is_told_once() -> None:
    state, backend = consented()
    flow.arm_delete(state)
    flow.delete_account(state, client_for(backend))

    assert flow.take_deleted_notice(state) is True
    assert flow.take_deleted_notice(state) is False


def test_sign_out_disarms_a_pending_deletion() -> None:
    state, _ = consented()
    flow.arm_delete(state)

    flow.sign_out(state)

    assert not flow.delete_armed(state)


def test_a_state_value_that_is_only_truthy_does_not_arm_the_deletion() -> None:
    state, backend = consented()
    state[flow.DELETE_ARMED] = "yes"

    with pytest.raises(BackendError):
        flow.delete_account(state, client_for(backend))
    assert backend.deletes == 0


# === S7-5: the references choice and the prepared PDF =================================

REFERENCES = [{"name": "Ada Referee", "title": "Manager"}]


def with_references(backend: FakeBackend | None = None) -> tuple[flow.State, FakeBackend]:
    state, backend = analyzed(backend)
    backend.optimize_answer = lambda: httpx2.Response(
        200, json=optimize_body(cv_extra={"references": REFERENCES})
    )
    optimize(state, backend)
    return state, backend


def test_the_references_are_in_the_pdf_by_default() -> None:
    state, backend = with_references()

    assert flow.include_references(state) is True
    flow.make_pdf(state, client_for(backend))

    assert backend.render_bodies[0]["include_references"] is True


def test_the_choice_is_sent_with_the_render_request() -> None:
    state, backend = with_references()
    flow.set_include_references(state, False)

    flow.make_pdf(state, client_for(backend))

    assert backend.render_bodies[0]["include_references"] is False
    assert flow.pdf_bytes(state) == PDF_OUT


def test_changing_the_choice_makes_the_prepared_pdf_stale() -> None:
    state, backend = with_references()
    flow.make_pdf(state, client_for(backend))
    assert flow.pdf_bytes(state) == PDF_OUT and not flow.pdf_is_stale(state)

    flow.set_include_references(state, False)

    assert flow.pdf_bytes(state) is None and flow.pdf_is_stale(state)
    flow.make_pdf(state, client_for(backend))  # asked again, with the new choice
    assert [b["include_references"] for b in backend.render_bodies] == [True, False]
    assert not flow.pdf_is_stale(state)


def test_changing_the_choice_back_makes_the_first_pdf_current_again() -> None:
    state, backend = with_references()
    flow.make_pdf(state, client_for(backend))
    flow.set_include_references(state, False)
    flow.set_include_references(state, True)

    assert flow.pdf_bytes(state) == PDF_OUT and not flow.pdf_is_stale(state)


def test_the_choice_means_nothing_for_a_cv_without_references() -> None:
    state, backend = analyzed()
    optimize(state, backend)  # the standard answer holds no references
    flow.make_pdf(state, client_for(backend))

    flow.set_include_references(state, False)

    assert flow.pdf_bytes(state) == PDF_OUT and not flow.pdf_is_stale(state)
    assert len(backend.render_bodies) == 1


def test_no_pdf_means_nothing_is_stale() -> None:
    state, _ = with_references()

    assert not flow.pdf_is_stale(state)


def test_a_new_optimization_clears_the_pdf_but_keeps_the_choice() -> None:
    state, backend = with_references()
    flow.set_include_references(state, False)
    flow.make_pdf(state, client_for(backend))

    optimize(state, backend)

    assert flow.pdf_bytes(state) is None and not flow.pdf_is_stale(state)
    assert flow.include_references(state) is False


@pytest.mark.parametrize(
    ("stored", "expected"), [(True, True), (False, False), (None, True), (0, True)]
)
def test_only_a_stored_false_leaves_the_references_out(stored: object, expected: bool) -> None:
    state: flow.State = {}
    state[flow.INCLUDE_REFERENCES] = stored

    assert flow.include_references(state) is expected


def test_set_include_references_stores_a_bool() -> None:
    state: flow.State = {}

    flow.set_include_references(state, 0)  # type: ignore[arg-type]
    assert state[flow.INCLUDE_REFERENCES] is False
    flow.set_include_references(state, True)
    assert state[flow.INCLUDE_REFERENCES] is True


@pytest.mark.parametrize(
    ("cv", "expected"),
    [
        ({"references": [{"name": "A"}]}, True),
        ({"references": []}, False),
        ({"references": None}, False),
        ({}, False),
        (None, False),
        ("references", False),  # not a CV at all
    ],
)
def test_has_references(cv: dict[str, object] | None, expected: bool) -> None:
    assert flow.has_references(cv) is expected


def test_the_fingerprint_follows_the_choice_only_when_there_are_references() -> None:
    with_refs = {"references": REFERENCES}
    without = {"summary": "x"}

    assert flow.cv_fingerprint(with_refs, "en", True) != flow.cv_fingerprint(with_refs, "en", False)
    assert flow.cv_fingerprint(without, "en", True) == flow.cv_fingerprint(without, "en", False)
    assert flow.cv_fingerprint(with_refs, "en") == flow.cv_fingerprint(with_refs, "en", True)
    assert flow.cv_fingerprint(with_refs, "en") != flow.cv_fingerprint(with_refs, "tr")


def test_the_choice_is_forgotten_with_the_session_and_with_the_account() -> None:
    state, backend = with_references()
    flow.set_include_references(state, False)
    state[flow.REFERENCES_BOX] = False
    flow.make_pdf(state, client_for(backend))

    flow.clear_session(state)

    assert state[flow.INCLUDE_REFERENCES] is True and state[flow.REFERENCES_BOX] is True
    assert state[flow.PDF_BYTES] is None

    state, backend = with_references()
    flow.set_include_references(state, False)
    state[flow.REFERENCES_BOX] = False
    flow.arm_delete(state)
    flow.delete_account(state, client_for(backend))

    assert state[flow.INCLUDE_REFERENCES] is True and state[flow.REFERENCES_BOX] is True
