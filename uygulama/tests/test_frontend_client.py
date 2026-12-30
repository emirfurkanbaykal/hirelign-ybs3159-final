"""The HTTP client: what it sends, and how every failure becomes a message safe to show."""

import json
from typing import Any

import httpx2
import pytest

from frontend.client import MAX_MESSAGE_CHARS, AccessToken, BackendClient, BackendError
from tests.frontend_helpers import (
    BASE,
    CV,
    JOB_TEXT,
    PASSWORD,
    PDF,
    FakeBackend,
    analysis_body,
    client_for,
    consent_body,
    error_body,
    optimize_body,
)

# === what is sent ====================================================================


def test_login_sends_the_form_and_returns_the_token() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json={"access_token": "abc", "expires_in": 60})

    token = client_for(handler).login("ada", PASSWORD)

    assert token == AccessToken("abc", 60)
    request = seen[0]
    assert (request.method, str(request.url)) == ("POST", f"{BASE}/api/v1/auth/login")
    assert request.headers["content-type"] == "application/x-www-form-urlencoded"
    assert "username=ada" in request.content.decode()
    assert "authorization" not in request.headers


def test_a_parse_posts_the_pdf_as_multipart_with_the_token() -> None:
    backend = FakeBackend()

    cv = client_for(backend).parse_cv("tok", PDF)

    assert cv == CV
    assert backend.calls == [("POST", "/api/v1/cv/parse")]
    body = backend.parse_bodies[0]
    assert PDF in body
    assert b'name="file"' in body and b'filename="cv.pdf"' in body
    assert b"Content-Type: application/pdf" in body


def test_the_token_goes_in_the_authorization_header_only() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=consent_body(required=False, accepted="2026-11"))

    client_for(handler).consent_status("secret-token")

    assert seen[0].headers["authorization"] == "Bearer secret-token"
    assert "secret-token" not in str(seen[0].url)
    assert "secret-token" not in seen[0].content.decode()


def test_accepting_the_policy_puts_the_version_as_json() -> None:
    bodies: list[Any] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        bodies.append((request.method, json.loads(request.content)))
        return httpx2.Response(200, json=consent_body(required=False, accepted="2026-11"))

    info = client_for(handler).accept_policy(
        "tok", "2026-11", explicit_consent=True, abroad_transfer=True
    )

    assert bodies == [
        ("PUT", {"policy_version": "2026-11", "explicit_consent": True, "abroad_transfer": True})
    ]
    assert info.consent_required is False and info.accepted_policy_version == "2026-11"


def test_the_boxes_are_sent_as_ticked_never_forced_true() -> None:
    # K-F1-1 (E46): the client sends what the person ticked; it never fills in a consent.
    bodies: list[Any] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        return httpx2.Response(200, json=consent_body(required=False, accepted="2026-11"))

    client_for(handler).accept_policy(
        "tok", "2026-11", explicit_consent=True, abroad_transfer=False
    )

    assert bodies == [
        {"policy_version": "2026-11", "explicit_consent": True, "abroad_transfer": False}
    ]
    assert "marketing_opt_in" not in bodies[0]


def test_a_redirect_is_not_followed_so_the_token_is_not_sent_elsewhere() -> None:
    hosts: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        hosts.append(request.url.host)
        return httpx2.Response(307, headers={"location": "http://evil.example/steal"})

    with pytest.raises(BackendError):
        client_for(handler).parse_cv("tok", PDF)
    assert hosts == ["backend.test"]


def test_the_token_does_not_show_in_its_repr() -> None:
    assert "abc" not in repr(AccessToken("abc", 60))


# === failures ========================================================================


def raising(error: Exception) -> BackendClient:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise error

    return client_for(handler)


def test_an_unreachable_backend_is_a_friendly_message_naming_the_address() -> None:
    with pytest.raises(BackendError) as caught:
        raising(httpx2.ConnectError("boom")).parse_cv("tok", PDF)
    assert caught.value.kind == "unreachable"
    assert BASE in caught.value.user_message
    assert "boom" not in caught.value.user_message


def test_a_timeout_is_its_own_message() -> None:
    with pytest.raises(BackendError) as caught:
        raising(httpx2.ReadTimeout("slow")).parse_cv("tok", PDF)
    assert caught.value.kind == "timeout"
    assert "too long" in caught.value.user_message


def test_any_other_network_failure_is_also_a_message_not_a_crash() -> None:
    with pytest.raises(BackendError) as caught:
        raising(httpx2.ReadError("reset")).parse_cv("tok", PDF)
    assert caught.value.kind == "unreachable"


def respond(status: int, body: Any = None, *, content: bytes | None = None) -> BackendClient:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if content is not None:
            return httpx2.Response(status, content=content)
        return httpx2.Response(status, json=body)

    return client_for(handler)


def parse_error(client: BackendClient) -> BackendError:
    with pytest.raises(BackendError) as caught:
        client.parse_cv("tok", PDF)
    return caught.value


def test_a_wrong_login_says_so_in_one_fixed_sentence() -> None:
    client = respond(401, error_body("whatever the server says", "not_authenticated"))
    with pytest.raises(BackendError) as caught:
        client.login("ada", "x")
    assert caught.value.kind == "unauthorized"
    assert caught.value.user_message == "Incorrect username or password."


def test_a_401_after_login_means_the_session_ran_out() -> None:
    error = parse_error(respond(401, error_body("x", "not_authenticated")))
    assert error.kind == "unauthorized"
    assert "sign in again" in error.user_message


def test_a_missing_consent_is_recognised_by_its_code() -> None:
    error = parse_error(respond(403, error_body("Accept the policy", "consent_required")))
    assert error.kind == "consent_required"
    assert "privacy policy" in error.user_message


def test_a_403_for_another_reason_shows_the_backend_message() -> None:
    error = parse_error(respond(403, error_body("Not for you", "forbidden")))
    assert error.kind == "rejected"
    assert error.user_message == "Not for you"


def test_an_outdated_policy_version_is_recognised() -> None:
    error = parse_error(respond(409, error_body("old", "policy_version_mismatch")))
    assert error.kind == "policy_mismatch"


@pytest.mark.parametrize("status", [400, 413, 415, 422])
def test_a_refused_upload_shows_what_the_backend_said(status: int) -> None:
    error = parse_error(respond(status, error_body("The PDF is too big for us.", "x")))
    assert error.kind == "rejected"
    assert error.user_message == "The PDF is too big for us."
    assert error.status == status


def test_a_4xx_without_a_readable_body_still_gets_a_sentence() -> None:
    error = parse_error(respond(418, content=b"<html>I'm a teapot</html>"))
    assert error.user_message == "The request was not accepted (error 418)."
    assert "teapot" not in error.user_message


def test_a_429_asks_to_wait() -> None:
    assert "wait" in parse_error(respond(429, error_body("q", "quota"))).user_message


@pytest.mark.parametrize("status", [502, 503, 504])
def test_a_model_outage_is_reported_as_unavailable(status: int) -> None:
    error = parse_error(respond(status, error_body("model down: key sk-123", "llm")))
    assert error.kind == "unavailable"
    assert "sk-123" not in error.user_message


def test_a_server_error_never_shows_its_body_but_gives_the_reference() -> None:
    body = error_body("Traceback: secret detail", "internal", request_id="req-42")
    error = parse_error(respond(500, body))
    assert error.kind == "server"
    assert "req-42" in error.user_message
    assert "secret" not in error.user_message


def test_a_server_error_without_a_reference_is_still_clean() -> None:
    error = parse_error(respond(500, content=b"Traceback (most recent call last)"))
    assert error.user_message == "The service ran into a problem. Please try again later."


def test_a_backend_message_is_cleaned_and_cut() -> None:
    nasty = "bad\x1b[31m\nline " + "x" * 1000
    error = parse_error(respond(422, error_body(nasty, "x")))
    assert "\x1b" not in error.user_message and "\n" not in error.user_message
    assert len(error.user_message) <= MAX_MESSAGE_CHARS == 300


def test_a_non_text_error_message_is_ignored() -> None:
    error = parse_error(respond(422, {"error": {"nested": 1}, "code": "x"}))
    assert error.user_message == "The request was not accepted (error 422)."


@pytest.mark.parametrize("body", [[1, 2], "text", 5, None])
def test_a_success_that_is_not_a_json_object_is_a_bad_response(body: Any) -> None:
    error = parse_error(respond(200, body))
    assert error.kind == "bad_response"


def test_a_success_that_is_not_json_is_a_bad_response() -> None:
    assert parse_error(respond(200, content=b"<html>")).kind == "bad_response"


@pytest.mark.parametrize(
    "body",
    [{}, {"access_token": "", "expires_in": 5}, {"access_token": "a"}, {"access_token": 1}, []],
)
def test_a_login_answer_without_a_usable_token_is_a_bad_response(body: Any) -> None:
    with pytest.raises(BackendError) as caught:
        respond(200, body).login("ada", PASSWORD)
    assert caught.value.kind == "bad_response"


@pytest.mark.parametrize(
    "body",
    [
        {},
        [],
        {**consent_body(required=True), "consent_required": "yes"},
        {**consent_body(required=True), "active_policy_version": None},
        {**consent_body(required=True), "accepted_policy_version": 3},
        {**consent_body(required=True), "accepted_at": 3},
    ],
)
def test_a_consent_answer_of_the_wrong_shape_is_a_bad_response(body: Any) -> None:
    with pytest.raises(BackendError) as caught:
        respond(200, body).consent_status("tok")
    assert caught.value.kind == "bad_response"


def test_the_error_carries_its_message_as_its_text() -> None:
    error = BackendError("Hello", kind="rejected", status=400)
    assert str(error) == "Hello" and error.user_message == "Hello"


def test_a_409_for_another_reason_shows_the_backend_message() -> None:
    error = parse_error(respond(409, error_body("The name is taken.", "conflict")))
    assert error.kind == "rejected"
    assert error.user_message == "The name is taken."


def test_a_long_backend_message_is_cut_at_300_characters() -> None:
    error = parse_error(respond(422, error_body("y" * 1000, "x")))
    assert error.user_message == "y" * 300


# === analyze ==========================================================================


def test_analyze_posts_the_cv_the_text_and_the_language_as_json_with_the_token() -> None:
    backend = FakeBackend()

    result = client_for(backend).analyze_match("tok", CV, JOB_TEXT, "en")

    assert backend.calls == [("POST", "/api/v1/match/analyze")]
    assert backend.analyze_bodies == [{"cv": CV, "job_text": JOB_TEXT, "language": "en"}]
    assert result.score == 85 and result.color_code == "GREEN"


def test_analyze_sends_the_token_in_the_header_only() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=analysis_body())

    client_for(handler).analyze_match("secret-token", CV, JOB_TEXT, "tr")

    assert seen[0].headers["authorization"] == "Bearer secret-token"
    assert "secret-token" not in seen[0].content.decode()
    assert seen[0].headers["content-type"] == "application/json"


def test_an_analyze_answer_the_page_cannot_read_is_a_bad_response() -> None:
    client = respond(200, {"scoring": {"score": "high"}})
    with pytest.raises(BackendError) as caught:
        client.analyze_match("tok", CV, JOB_TEXT, "en")
    assert caught.value.kind == "bad_response"
    assert "high" not in caught.value.user_message


@pytest.mark.parametrize(
    ("status", "text"),
    [
        (422, "The posting says nothing we can use."),
        (413, "The request is too large."),
    ],
)
def test_a_refused_analysis_shows_what_the_backend_said(status: int, text: str) -> None:
    client = respond(status, error_body(text, "x"))
    with pytest.raises(BackendError) as caught:
        client.analyze_match("tok", CV, JOB_TEXT, "en")
    assert caught.value.user_message == text and caught.value.kind == "rejected"


@pytest.mark.parametrize("status", [500, 502, 503])
def test_an_analysis_failure_on_the_server_is_a_friendly_sentence(status: int) -> None:
    client = respond(status, error_body("Traceback: key sk-1 is invalid", "internal", "req-9"))
    with pytest.raises(BackendError) as caught:
        client.analyze_match("tok", CV, JOB_TEXT, "en")
    assert "sk-1" not in caught.value.user_message and "Traceback" not in caught.value.user_message


# === optimize and render (card S6-4) ==================================================


def test_optimize_posts_the_cv_the_job_as_read_and_the_language_with_the_token() -> None:
    from tests.frontend_helpers import LETTER_TEXT

    backend = FakeBackend()
    job = {"job_title": "Senior Backend Developer", "mandatory_skills": ["Python"]}

    result = client_for(backend).optimize_match("tok", CV, job, "en", "Acme")

    assert backend.calls == [("POST", "/api/v1/match/optimize")]
    assert backend.optimize_bodies == [
        {"cv": CV, "job": job, "language": "en", "company_name": "Acme"}
    ]
    assert result.uplift is not None and result.uplift.delta == 25
    assert result.letter is not None and result.letter.text == LETTER_TEXT


@pytest.mark.parametrize("company", [None, ""])
def test_optimize_sends_no_company_name_when_there_is_none(company: str | None) -> None:
    backend = FakeBackend()

    client_for(backend).optimize_match("tok", CV, {"job_title": "x"}, "tr", company)

    assert "company_name" not in backend.optimize_bodies[0]


def test_optimize_waits_longer_than_the_other_calls_and_never_less() -> None:
    seen: dict[str, float | None] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen[request.url.path] = request.extensions["timeout"]["read"]
        if request.url.path.endswith("optimize"):
            return httpx2.Response(200, json=optimize_body())
        return httpx2.Response(200, json=analysis_body())

    client = BackendClient(
        "http://backend.test",
        timeout=10,
        optimize_timeout=90,
        transport=httpx2.MockTransport(handler),
    )
    client.analyze_match("tok", CV, JOB_TEXT, "en")
    client.optimize_match("tok", CV, {"job_title": "x"}, "en")

    assert seen == {"/api/v1/match/analyze": 10, "/api/v1/match/optimize": 90}
    shorter = BackendClient("http://backend.test", timeout=60, optimize_timeout=5)
    assert shorter._optimize_timeout == 60  # an optimization never gets less than a normal call
    assert BackendClient("http://backend.test", timeout=45)._optimize_timeout == 45


def test_a_slow_optimization_is_a_timeout_message_not_a_crash() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("slow", request=request)

    with pytest.raises(BackendError) as caught:
        client_for(handler).optimize_match("tok", CV, {"job_title": "x"}, "en")

    assert caught.value.kind == "timeout"


def test_an_optimize_answer_the_page_cannot_read_is_a_bad_response() -> None:
    client = respond(200, {"outcome": {"tailoring": {"status": "optimized"}}})
    with pytest.raises(BackendError) as caught:
        client.optimize_match("tok", CV, {"job_title": "x"}, "en")
    assert caught.value.kind == "bad_response"


def test_a_locked_optimization_shows_what_the_backend_said() -> None:
    text = "Your score is too low to optimize."
    client = respond(422, error_body(text, "optimization_locked"))
    with pytest.raises(BackendError) as caught:
        client.optimize_match("tok", CV, {"job_title": "x"}, "en")
    assert caught.value.user_message == text and caught.value.kind == "rejected"


def test_render_returns_the_pdf_bytes_and_sends_the_cv_as_json() -> None:
    from tests.frontend_helpers import PDF_OUT

    backend = FakeBackend()

    data = client_for(backend).render_pdf("tok", CV, "en")

    assert data == PDF_OUT
    assert backend.render_bodies == [{"cv": CV, "language": "en", "include_references": True}]


def test_render_sends_the_references_choice() -> None:
    backend = FakeBackend()
    client = client_for(backend)

    client.render_pdf("tok", CV, "en", False)
    client.render_pdf("tok", CV, "tr", include_references=True)

    assert [body["include_references"] for body in backend.render_bodies] == [False, True]


def test_render_refuses_something_that_is_not_a_pdf() -> None:
    client = respond(200, content=b"<html>not a pdf</html>")
    with pytest.raises(BackendError) as caught:
        client.render_pdf("tok", CV, "en")
    assert caught.value.kind == "bad_response"


@pytest.mark.parametrize("status", [401, 422, 503])
def test_a_refused_render_is_a_message(status: int) -> None:
    client = respond(status, error_body("no", "x"))
    with pytest.raises(BackendError):
        client.render_pdf("tok", CV, "en")


def test_render_asks_for_a_pdf_and_optimize_for_json() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen[request.url.path] = request.headers["accept"]
        if request.url.path.endswith("render"):
            return httpx2.Response(200, content=b"%PDF-1.7 x")
        return httpx2.Response(200, json=optimize_body())

    client = client_for(handler)
    client.render_pdf("tok", CV, "en")
    client.optimize_match("tok", CV, {"job_title": "x"}, "en")

    assert seen == {
        "/api/v1/cv/render": "application/pdf",
        "/api/v1/match/optimize": "application/json",
    }


def test_the_optimization_timeout_has_a_default_of_three_minutes() -> None:
    from frontend.config import FrontendSettings

    assert FrontendSettings(_env_file=None).backend_optimize_timeout_seconds == 180.0


# === deleting the account (card S6-5) =================================================


def test_delete_sends_a_delete_with_the_token_and_nothing_else() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(204)

    client_for(handler).delete_account("secret-token")

    (request,) = seen
    assert (request.method, request.url.path) == ("DELETE", "/api/v1/users/me")
    assert request.headers["authorization"] == "Bearer secret-token"
    assert request.content == b""


@pytest.mark.parametrize("status", [200, 202])
def test_delete_wants_the_204_the_api_promises(status: int) -> None:
    with pytest.raises(BackendError) as caught:
        respond(status, {}).delete_account("tok")
    assert caught.value.kind == "bad_response"


@pytest.mark.parametrize(
    ("status", "kind"),
    [(401, "unauthorized"), (500, "server"), (503, "unavailable"), (429, "rejected")],
)
def test_a_failed_delete_is_a_message_with_its_kind(status: int, kind: str) -> None:
    with pytest.raises(BackendError) as caught:
        respond(status, error_body("x", "y")).delete_account("tok")
    assert caught.value.kind == kind


def test_a_delete_nobody_answers_is_a_message() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("down", request=request)

    with pytest.raises(BackendError) as caught:
        client_for(handler).delete_account("tok")
    assert caught.value.kind == "unreachable"
