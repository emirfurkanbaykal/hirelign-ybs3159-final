"""The page itself, run by Streamlit's own test runner against a fake backend."""

from collections.abc import Callable, Iterator

import httpx2
import pytest
from streamlit.proto.TextInput_pb2 import TextInput
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.element_tree import Button

import frontend.ui as ui
from frontend import flow
from frontend.client import BackendClient
from frontend.config import get_frontend_settings
from tests.frontend_helpers import (
    BASE,
    CV,
    PASSWORD,
    PDF,
    POLICY,
    FakeBackend,
    client_for,
    error_body,
)

APP = str(__import__("pathlib").Path(__file__).resolve().parent.parent / "frontend" / "app.py")


@pytest.fixture(autouse=True)
def settings_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("BACKEND_URL", BASE)
    monkeypatch.delenv("FRONTEND_MAX_UPLOAD_MB", raising=False)
    get_frontend_settings.cache_clear()
    yield
    get_frontend_settings.cache_clear()


def start(
    monkeypatch: pytest.MonkeyPatch, backend: Callable[[httpx2.Request], httpx2.Response]
) -> AppTest:
    def make_client(settings: object) -> BackendClient:
        return client_for(backend)

    monkeypatch.setattr(ui, "_client", make_client)
    at = AppTest.from_file(APP, default_timeout=15)
    at.run()
    return at


def sign_in(at: AppTest, password: str = PASSWORD) -> None:
    at.sidebar.text_input[0].set_value("ada")
    at.sidebar.text_input[1].set_value(password)
    at.sidebar.button[0].click().run()


def accept(at: AppTest) -> None:
    at.checkbox[0].check().run()
    at.checkbox[1].check().run()
    button(at, "Accept and continue").click().run()


def button(at: AppTest, label: str) -> Button:
    return next(b for b in at.button if b.label == label)


def texts(elements: object) -> list[str]:
    return [str(getattr(e, "value", e)) for e in elements]  # type: ignore[attr-defined]


def ready(monkeypatch: pytest.MonkeyPatch, backend: FakeBackend | None = None) -> AppTest:
    at = start(monkeypatch, backend or FakeBackend())
    sign_in(at)
    return at


# === first look =======================================================================


def test_the_page_opens_with_a_sidebar_and_nothing_to_upload_yet(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = start(monkeypatch, FakeBackend())

    assert not at.exception
    assert texts(at.title) == ["CV Analyzer"]
    assert [t.label for t in at.sidebar.text_input] == ["Username", "Password"]
    assert any("Sign in" in b.label for b in at.sidebar.button)
    assert len(at.file_uploader) == 0  # not even drawn before the sign-in and the consent
    assert not [b for b in at.button if b.label == "Parse CV"]
    assert len(at.tabs) == 0
    assert any("Sign in from the sidebar" in t for t in texts(at.info))
    assert any(BASE in t for t in texts(at.sidebar.caption))
    assert any("5 MB" in t for t in texts(at.sidebar.caption))


def test_the_page_is_wide_and_has_a_professional_title(monkeypatch: pytest.MonkeyPatch) -> None:
    import streamlit as st

    seen: dict[str, object] = {}
    monkeypatch.setattr(st, "set_page_config", lambda **kwargs: seen.update(kwargs))

    start(monkeypatch, FakeBackend())

    assert seen["layout"] == "wide"
    assert seen["page_title"] == "Hirelign · CV Analyzer"
    assert seen["initial_sidebar_state"] == "expanded"


def test_the_password_box_hides_what_is_typed(monkeypatch: pytest.MonkeyPatch) -> None:
    at = start(monkeypatch, FakeBackend())
    assert at.sidebar.text_input[1].proto.type == TextInput.PASSWORD


def test_the_uploader_takes_pdf_only(monkeypatch: pytest.MonkeyPatch) -> None:
    at = ready(monkeypatch)
    assert at.file_uploader[0].proto.type == [".pdf"]
    assert at.file_uploader[0].proto.multiple_files is False


def test_a_plain_http_remote_backend_gets_a_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BACKEND_URL", "http://api.example.com")
    get_frontend_settings.cache_clear()
    at = start(monkeypatch, FakeBackend())
    assert any("plain http" in t for t in texts(at.sidebar.warning))


def test_a_bad_configuration_is_a_message_not_a_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BACKEND_URL", "not-a-url")
    get_frontend_settings.cache_clear()
    at = AppTest.from_file(APP, default_timeout=15)
    at.run()
    assert not at.exception
    assert any("not configured correctly" in t for t in texts(at.error))


# === signing in =======================================================================


def test_a_wrong_password_is_a_friendly_error_and_stays_signed_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = start(monkeypatch, FakeBackend())
    sign_in(at, "a-wrong-password")

    assert not at.exception
    assert any("Incorrect username or password" in t for t in texts(at.error))
    assert at.session_state[flow.TOKEN] is None


def test_the_consent_is_asked_before_anything_can_be_parsed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = FakeBackend(accepted=False)
    at = start(monkeypatch, backend)
    sign_in(at)

    assert len(at.file_uploader) == 0 and len(at.tabs) == 0  # the screen is all there is
    assert any(POLICY in t for t in texts(at.subheader) + texts(at.markdown))
    assert button(at, "Accept and continue").disabled  # the box is not ticked
    assert not [b for b in at.button if b.label == "Parse CV"]

    accept(at)

    assert len(at.file_uploader) == 1
    assert any(f"{POLICY} accepted" in t for t in texts(at.sidebar.caption))
    assert ("PUT", "/api/v1/consent/me") in backend.calls


# === the whole flow ===================================================================


def test_upload_parse_and_see_the_result(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    at = ready(monkeypatch, backend)
    at.file_uploader[0].upload("cv.pdf", PDF, "application/pdf").run()
    assert not button(at, "Parse CV").disabled

    button(at, "Parse CV").click().run()

    assert not at.exception
    assert any("was parsed" in t for t in texts(at.success))
    assert at.session_state[flow.PARSED_CV] == CV
    assert len(at.json) >= 1  # the preview, and the tab
    assert backend.calls[-1] == ("POST", "/api/v1/cv/parse")
    assert PDF in backend.parse_bodies[0]


def test_the_parsed_cv_and_the_file_survive_further_reruns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = ready(monkeypatch)
    at.file_uploader[0].upload("cv.pdf", PDF, "application/pdf").run()
    button(at, "Parse CV").click().run()

    at.run()  # any other click is a rerun of the whole script
    at.run()

    assert at.session_state[flow.PARSED_CV] == CV
    assert flow.current_upload(at.session_state) is not None  # type: ignore[arg-type]
    assert not button(at, "Parse CV").disabled  # parse again without uploading again
    assert any(CV["personal"]["full_name"] in str(j.value) for j in at.json)  # type: ignore[index]


def test_a_second_parse_reuses_the_kept_file(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    at = ready(monkeypatch, backend)
    at.file_uploader[0].upload("cv.pdf", PDF, "application/pdf").run()
    button(at, "Parse CV").click().run()
    button(at, "Parse CV").click().run()
    assert len(backend.parse_bodies) == 2


def test_a_file_that_is_not_a_pdf_is_refused_with_a_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = ready(monkeypatch)
    at.file_uploader[0].upload("cv.pdf", b"this is plain text", "application/pdf").run()

    assert any("real PDF" in t for t in texts(at.error))
    assert button(at, "Parse CV").disabled


def test_a_refused_file_replaces_the_one_kept_before_it(monkeypatch: pytest.MonkeyPatch) -> None:
    at = ready(monkeypatch)
    at.file_uploader[0].upload("cv.pdf", PDF, "application/pdf").run()
    assert at.session_state[flow.UPLOAD] is not None

    at.file_uploader[0].upload("cv.pdf", b"not a pdf", "application/pdf").run()

    assert at.session_state[flow.UPLOAD] is None  # never parse the old file under the new one
    assert button(at, "Parse CV").disabled


def test_an_empty_file_chooser_means_no_kept_file(monkeypatch: pytest.MonkeyPatch) -> None:
    at = ready(monkeypatch)
    at.session_state[flow.UPLOAD] = flow.UploadedCv("old.pdf", PDF, "abc")

    at.run()  # the chooser is empty: the page mirrors it

    assert at.session_state[flow.UPLOAD] is None
    assert button(at, "Parse CV").disabled


def test_a_file_over_the_limit_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    at = ready(monkeypatch)
    at.file_uploader[0].upload("cv.pdf", PDF + b"0" * (5 * 1024 * 1024), "application/pdf").run()

    assert any("the limit is 5 MB" in t for t in texts(at.error))
    assert button(at, "Parse CV").disabled


def test_the_limit_follows_the_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRONTEND_MAX_UPLOAD_MB", "1")
    get_frontend_settings.cache_clear()
    at = ready(monkeypatch)
    at.file_uploader[0].upload("cv.pdf", PDF + b"0" * (1024 * 1024), "application/pdf").run()
    assert any("the limit is 1 MB" in t for t in texts(at.error))


# === errors never crash the page ======================================================


def parse_with(monkeypatch: pytest.MonkeyPatch, answer: Callable[[], httpx2.Response]) -> AppTest:
    backend = FakeBackend()
    backend.parse_answer = answer
    at = ready(monkeypatch, backend)
    at.file_uploader[0].upload("cv.pdf", PDF, "application/pdf").run()
    button(at, "Parse CV").click().run()
    return at


@pytest.mark.parametrize(
    ("status", "text"),
    [
        (400, "no file here"),
        (413, "no file here"),
        (415, "no file here"),
        (422, "no file here"),
        (500, "ran into a problem"),
        (502, "temporarily unavailable"),
        (503, "temporarily unavailable"),
    ],
)
def test_a_4xx_or_5xx_is_a_friendly_error(
    monkeypatch: pytest.MonkeyPatch, status: int, text: str
) -> None:
    at = parse_with(
        monkeypatch, lambda: httpx2.Response(status, json=error_body("no file here", "x"))
    )

    assert not at.exception
    assert len(at.error) == 1 and text in texts(at.error)[0]
    assert "BackendError" not in texts(at.error)[0]
    assert at.session_state[flow.PARSED_CV] is None
    assert not button(at, "Parse CV").disabled  # the file is kept: try again


def test_an_unreachable_backend_is_a_friendly_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse() -> httpx2.Response:
        raise httpx2.ConnectError("[Errno 111] Connection refused")

    at = parse_with(monkeypatch, refuse)

    assert not at.exception
    messages = texts(at.error)
    assert any("Cannot reach the backend" in t for t in messages)
    assert not any("Errno" in t or "Traceback" in t for t in messages)


def test_a_surprise_inside_the_page_is_caught_too(monkeypatch: pytest.MonkeyPatch) -> None:
    def surprise() -> httpx2.Response:
        raise RuntimeError("something nobody planned for: secret")

    at = parse_with(monkeypatch, surprise)

    assert not at.exception
    assert texts(at.error) == ["Something went wrong. Please try again."]


def test_a_session_that_ran_out_asks_to_sign_in_and_keeps_the_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = parse_with(monkeypatch, lambda: httpx2.Response(401, json=error_body("x", "y")))

    assert any("sign in again" in t for t in texts(at.error))
    assert at.session_state[flow.UPLOAD] is not None
    at.run()
    assert any("Sign in" in b.label for b in at.sidebar.button)


# === signing out ======================================================================


def test_signing_out_clears_the_file_and_the_result(monkeypatch: pytest.MonkeyPatch) -> None:
    at = ready(monkeypatch)
    at.file_uploader[0].upload("cv.pdf", PDF, "application/pdf").run()
    button(at, "Parse CV").click().run()

    next(b for b in at.sidebar.button if "Sign out" in b.label).click().run()

    assert not at.exception
    assert at.session_state[flow.PARSED_CV] is None and at.session_state[flow.UPLOAD] is None
    assert at.session_state[flow.TOKEN] is None
    assert len(at.file_uploader) == 0 and len(at.json) == 0  # back to the sign-in screen
