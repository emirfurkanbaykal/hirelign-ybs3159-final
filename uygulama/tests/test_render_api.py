"""POST /api/v1/cv/render: a CV in, a PDF out; nothing stored (card S6-4)."""

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_pdf_renderer
from app.core.phrasing import Language
from app.schemas.cv import CV
from tests.disk_guard import forbid_disk_writes
from tests.match_helpers import cv_json, make_match_app
from tests.pdf_engine import real_engine

RENDER = "/api/v1/cv/render"
FAKE_PDF = b"%PDF-1.7\nfake\n%%EOF"


class RecordingRenderer:
    def __init__(self) -> None:
        self.calls: list[tuple[CV, Language]] = []
        self.flags: list[bool] = []

    async def render_pdf(
        self, cv: CV, *, language: Language = "en", include_references: bool = True
    ) -> io.BytesIO:
        self.calls.append((cv, language))
        self.flags.append(include_references)
        return io.BytesIO(FAKE_PDF)


def test_a_cv_comes_back_as_a_pdf_that_is_not_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    renderer = RecordingRenderer()
    match.app.dependency_overrides[get_pdf_renderer] = lambda: renderer

    with TestClient(match.app) as client:
        answer = client.post(
            RENDER, json={"cv": cv_json(), "language": "en"}, headers=match.headers
        )

    assert answer.status_code == 200
    assert answer.content == FAKE_PDF
    assert answer.headers["content-type"] == "application/pdf"
    assert answer.headers["cache-control"] == "no-store"
    assert "attachment" in answer.headers["content-disposition"]
    assert renderer.calls[0][1] == "en"


def test_the_language_is_turkish_unless_said_otherwise(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    renderer = RecordingRenderer()
    match.app.dependency_overrides[get_pdf_renderer] = lambda: renderer

    with TestClient(match.app) as client:
        client.post(RENDER, json={"cv": cv_json()}, headers=match.headers)

    assert renderer.calls[0][1] == "tr"


def test_the_references_are_printed_unless_the_request_says_otherwise(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    renderer = RecordingRenderer()
    match.app.dependency_overrides[get_pdf_renderer] = lambda: renderer

    with TestClient(match.app) as client:
        client.post(RENDER, json={"cv": cv_json()}, headers=match.headers)
        client.post(
            RENDER, json={"cv": cv_json(), "include_references": True}, headers=match.headers
        )
        client.post(
            RENDER, json={"cv": cv_json(), "include_references": False}, headers=match.headers
        )

    assert renderer.flags == [True, True, False]


@pytest.mark.parametrize("value", ["no", "false", 0, 1, 2, None, [], {}])
def test_the_references_flag_must_be_a_boolean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: object
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    renderer = RecordingRenderer()
    match.app.dependency_overrides[get_pdf_renderer] = lambda: renderer

    with TestClient(match.app) as client:
        answer = client.post(
            RENDER, json={"cv": cv_json(), "include_references": value}, headers=match.headers
        )

    assert answer.status_code == 422 and renderer.calls == []


def test_it_needs_a_signed_in_person_who_accepted_the_policy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, consent=False)
    renderer = RecordingRenderer()
    match.app.dependency_overrides[get_pdf_renderer] = lambda: renderer

    with TestClient(match.app) as client:
        anonymous = client.post(RENDER, json={"cv": cv_json()})
        no_consent = client.post(RENDER, json={"cv": cv_json()}, headers=match.headers)

    assert anonymous.status_code == 401
    assert no_consent.status_code == 403
    assert renderer.calls == []


@pytest.mark.parametrize(
    "body", [{}, {"cv": {"contact": 5}}, {"cv": {}, "extra": 1}, {"cv": {}, "language": "de"}]
)
def test_a_body_that_is_not_a_cv_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: dict[str, object]
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    renderer = RecordingRenderer()
    match.app.dependency_overrides[get_pdf_renderer] = lambda: renderer

    with TestClient(match.app) as client:
        answer = client.post(RENDER, json=body, headers=match.headers)

    assert answer.status_code == 422 and renderer.calls == []


def test_the_real_renderer_makes_a_readable_pdf_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_engine()  # skips where this machine cannot load WeasyPrint (no Pango)
    match = make_match_app(tmp_path, monkeypatch)

    with forbid_disk_writes(), TestClient(match.app) as client:
        answer = client.post(
            RENDER, json={"cv": cv_json(), "language": "en"}, headers=match.headers
        )

    assert answer.status_code == 200 and answer.content.startswith(b"%PDF-")
    assert len(answer.content) > 1000


def test_the_real_pdf_holds_the_references_only_when_asked_to_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import io

    import pdfplumber

    real_engine()
    match = make_match_app(tmp_path, monkeypatch)
    cv = cv_json() | {"references": [{"name": "Zed Referee", "email": "zed@example.com"}]}

    def text(include: bool | None) -> str:
        body: dict[str, object] = {"cv": cv, "language": "en"}
        if include is not None:
            body["include_references"] = include
        answer = client.post(RENDER, json=body, headers=match.headers)
        assert answer.status_code == 200
        assert answer.headers["cache-control"] == "no-store"
        with pdfplumber.open(io.BytesIO(answer.content)) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)

    with forbid_disk_writes(), TestClient(match.app) as client:
        default, shown, hidden = text(None), text(True), text(False)

    assert "Zed Referee" in default and "zed@example.com" in shown and "REFERENCES" in shown
    assert "Zed Referee" not in hidden and "REFERENCES" not in hidden
