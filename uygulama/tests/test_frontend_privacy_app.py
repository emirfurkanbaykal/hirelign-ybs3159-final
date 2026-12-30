"""The consent gate and the Privacy & Data section (card S6-5), run against a fake backend."""

import httpx2
import pytest
from streamlit.testing.v1 import AppTest

from frontend import flow
from tests.frontend_helpers import CV, JOB_TEXT, PDF, POLICY, FakeBackend, error_body
from tests.test_frontend_app import (  # noqa: F401  (settings_env is an autouse fixture)
    accept,
    button,
    ready,
    settings_env,
    sign_in,
    start,
    texts,
)

DELETE = "Delete My Account & Data"
SURE = "Yes, permanently delete everything"


def sidebar_button(at: AppTest, label: str) -> bool:
    return any(b.label == label for b in at.sidebar.button)


def click_sidebar(at: AppTest, label: str) -> AppTest:
    return next(b for b in at.sidebar.button if b.label == label).click().run()


def api_calls(backend: FakeBackend) -> list[tuple[str, str]]:
    return [c for c in backend.calls if c != ("POST", "/api/v1/auth/login")]


# === the gate =========================================================================


def test_signed_out_there_is_nothing_to_upload_and_nothing_is_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = FakeBackend()
    at = start(monkeypatch, backend)

    assert len(at.file_uploader) == 0 and len(at.tabs) == 0
    assert any("accept the privacy policy" in t for t in texts(at.info))
    assert backend.calls == []


def test_an_account_that_has_not_agreed_sees_the_policy_and_nothing_else(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = FakeBackend(accepted=False)
    at = start(monkeypatch, backend)
    sign_in(at)

    page = " ".join(texts(at.markdown) + texts(at.subheader))
    assert "in memory" in page and "never written to a disk" in page  # zero disk
    assert "delete your account" in page  # the right to be forgotten
    assert POLICY in page
    assert len(at.file_uploader) == 0 and len(at.tabs) == 0
    assert not [b for b in at.button if b.label in {"Parse CV", "Analyze Match"}]
    assert not any(c[1].startswith("/api/v1/cv") for c in backend.calls)


def test_the_sidebar_says_where_the_policy_stands(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend(accepted=False)
    at = start(monkeypatch, backend)
    sign_in(at)
    assert any("not accepted yet" in t for t in texts(at.sidebar.caption))

    accept(at)

    assert any(f"{POLICY} accepted" in t for t in texts(at.sidebar.caption))
    assert not any("not accepted yet" in t for t in texts(at.sidebar.caption))


def test_the_box_must_be_ticked_and_ticking_it_sends_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = FakeBackend(accepted=False)
    at = start(monkeypatch, backend)
    sign_in(at)
    assert button(at, "Accept and continue").disabled

    at.checkbox[0].check().run()
    assert button(at, "Accept and continue").disabled  # K-F1-1: both consents are needed
    assert "United States" in at.checkbox[1].label  # the transfer abroad is named

    at.checkbox[1].check().run()

    assert not button(at, "Accept and continue").disabled
    assert ("PUT", "/api/v1/consent/me") not in backend.calls  # a tick is not yet a consent


def test_agreeing_is_sent_to_the_backend_and_opens_the_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = FakeBackend(accepted=False)
    at = start(monkeypatch, backend)
    sign_in(at)

    accept(at)

    assert backend.calls.count(("PUT", "/api/v1/consent/me")) == 1
    assert backend.accepted
    assert len(at.file_uploader) == 1 and len(at.tabs) == 4
    assert not at.exception


def test_a_failed_agreement_keeps_the_gate_shut(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend(accepted=False)

    def failing(request: httpx2.Request) -> httpx2.Response:
        if request.method == "PUT":
            return httpx2.Response(500, json=error_body("x", "internal"))
        return backend(request)

    at = start(monkeypatch, failing)
    sign_in(at)
    accept(at)

    assert any("ran into a problem" in t for t in texts(at.error))
    assert len(at.file_uploader) == 0 and len(at.tabs) == 0


def test_the_next_person_does_not_inherit_a_ticked_box(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend(accepted=False)
    at = start(monkeypatch, backend)
    sign_in(at)
    at.checkbox[0].check().run()

    click_sidebar(at, "Sign out and clear my data")
    backend.accepted = False
    sign_in(at)

    assert at.checkbox[0].value is False and at.checkbox[1].value is False
    assert button(at, "Accept and continue").disabled


def test_an_account_that_cannot_be_read_stays_locked_and_can_try_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = FakeBackend()
    reads = {"n": 0}

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.method == "GET" and request.url.path == "/api/v1/consent/me":
            reads["n"] += 1
            if reads["n"] == 1:
                return httpx2.Response(500, json=error_body("x", "internal"))
        return backend(request)

    at = start(monkeypatch, handler)
    sign_in(at)

    assert len(at.file_uploader) == 0 and len(at.tabs) == 0
    assert any("nothing is unlocked" in t for t in texts(at.warning))

    button(at, "Try again").click().run()

    assert len(at.file_uploader) == 1


def test_a_policy_that_changes_locks_the_page_again(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    at = ready(monkeypatch, backend)
    assert len(at.file_uploader) == 1

    backend.accepted = False
    at.session_state[flow.CONSENT] = None  # the page asks the backend again
    at.run()

    assert len(at.file_uploader) == 0 and [b for b in at.button if b.label == "Accept and continue"]


# === Privacy & Data ===================================================================


def test_the_section_is_in_the_sidebar_once_signed_in(monkeypatch: pytest.MonkeyPatch) -> None:
    at = start(monkeypatch, FakeBackend())
    assert "Privacy & Data" not in texts(at.sidebar.subheader)

    sign_in(at)

    assert "Privacy & Data" in texts(at.sidebar.subheader)
    assert sidebar_button(at, DELETE)
    assert [e for e in at.sidebar.expander if e.label == "What happens to my data"]


def test_the_section_is_there_even_before_the_policy_is_accepted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = start(monkeypatch, FakeBackend(accepted=False))
    sign_in(at)

    assert sidebar_button(at, DELETE)  # the right to be forgotten does not wait for a consent


# === deleting =========================================================================


def test_the_first_click_only_asks_and_sends_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    at = ready(monkeypatch, backend)

    click_sidebar(at, DELETE)

    assert backend.deletes == 0
    assert any("Are you sure" in t for t in texts(at.sidebar.error))
    assert any("cannot be undone" in t for t in texts(at.sidebar.error))
    assert sidebar_button(at, SURE) and sidebar_button(at, "Cancel")
    assert not sidebar_button(at, DELETE)


def test_cancel_goes_back_and_sends_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    at = ready(monkeypatch, backend)
    click_sidebar(at, DELETE)

    click_sidebar(at, "Cancel")

    assert backend.deletes == 0 and sidebar_button(at, DELETE) and not sidebar_button(at, SURE)
    assert at.session_state[flow.TOKEN] is not None


def test_the_question_stays_until_it_is_answered_and_other_reruns_do_not_confirm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = FakeBackend()
    at = ready(monkeypatch, backend)
    click_sidebar(at, DELETE)

    at.run()
    at.run()

    assert backend.deletes == 0 and sidebar_button(at, SURE)


def test_the_second_click_deletes_once_and_resets_the_page(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    at = ready(monkeypatch, backend)
    at.file_uploader[0].upload("cv.pdf", PDF, "application/pdf").run()
    button(at, "Parse CV").click().run()
    assert at.session_state[flow.PARSED_CV] == CV
    click_sidebar(at, DELETE)

    click_sidebar(at, SURE)

    assert not at.exception
    assert backend.deletes == 1
    assert at.session_state[flow.TOKEN] is None
    assert at.session_state[flow.PARSED_CV] is None and at.session_state[flow.UPLOAD] is None
    assert len(at.file_uploader) == 0 and len(at.tabs) == 0  # the first screen again
    assert any("sign in" in t.lower() for t in texts(at.info))
    assert any("deleted" in t for t in texts(at.success))
    assert [b for b in at.sidebar.button if "Sign in" in b.label]  # the sign-in form is back


def test_the_notice_of_the_deletion_is_shown_once(monkeypatch: pytest.MonkeyPatch) -> None:
    at = ready(monkeypatch)
    click_sidebar(at, DELETE)
    click_sidebar(at, SURE)
    assert any("deleted" in t for t in texts(at.success))

    at.run()

    assert not any("deleted" in t for t in texts(at.success))


def test_after_the_deletion_nothing_of_the_work_is_left_in_the_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = ready(monkeypatch)
    at.file_uploader[0].upload("cv.pdf", PDF, "application/pdf").run()
    button(at, "Parse CV").click().run()
    at.tabs[2].text_area[0].set_value(JOB_TEXT).run()
    button(at, "Analyze Match").click().run()
    click_sidebar(at, DELETE)

    click_sidebar(at, SURE)

    for key in (flow.MATCH_RESULTS, flow.OPTIMIZED, flow.PDF_BYTES, flow.UPLOAD, flow.PARSED_CV):
        assert at.session_state[key] is None, key
    assert at.session_state[flow.COMPANY_NAME] == ""
    assert not at.exception


def test_the_page_works_again_after_a_deletion(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    at = ready(monkeypatch, backend)
    at.file_uploader[0].upload("cv.pdf", PDF, "application/pdf").run()
    button(at, "Parse CV").click().run()
    at.tabs[2].text_area[0].set_value(JOB_TEXT).run()
    click_sidebar(at, DELETE)
    click_sidebar(at, SURE)

    backend.accepted = False  # a new account: it has not agreed to anything yet
    sign_in(at)
    assert [b for b in at.button if b.label == "Accept and continue"]
    accept(at)

    assert not at.exception and len(at.file_uploader) == 1
    assert button(at, "Parse CV").disabled  # no file yet
    assert at.tabs[2].text_area[0].value == ""  # nothing of the old posting


def test_a_failed_deletion_keeps_the_session_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend()
    backend.delete_answer = lambda: httpx2.Response(500, json=error_body("x", "internal"))
    at = ready(monkeypatch, backend)
    at.file_uploader[0].upload("cv.pdf", PDF, "application/pdf").run()
    button(at, "Parse CV").click().run()
    click_sidebar(at, DELETE)

    click_sidebar(at, SURE)

    assert backend.deletes == 1
    assert any("ran into a problem" in t for t in texts(at.sidebar.error))
    assert at.session_state[flow.PARSED_CV] == CV and at.session_state[flow.TOKEN] is not None
    assert not any("deleted" in t for t in texts(at.success))
    at.run()
    assert sidebar_button(at, DELETE) and not sidebar_button(at, SURE)  # two clicks again


def test_delete_works_for_an_account_that_has_not_agreed(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = FakeBackend(accepted=False)
    at = start(monkeypatch, backend)
    sign_in(at)

    click_sidebar(at, DELETE)
    click_sidebar(at, SURE)

    assert backend.deletes == 1 and at.session_state[flow.TOKEN] is None
