"""S7-7: the whole web flow in one test: upload, review, match, confirm a skill, optimize, PDF.

Streamlit's own test runner drives the real page (the same script a browser runs) against a fake
backend that answers like the real one. The fake backend's optimizer rewrites the bullet points
of the CV it is sent, so the CV that comes out of each step is the one that went into it. All data
is fictional; nothing needs a model, a key or a disk.
"""

import copy
import re
from typing import Any, cast

import httpx2
import pytest
from streamlit.testing.v1 import AppTest

from app.schemas.cv import CV
from frontend import flow
from tests.disk_guard import forbid_disk_writes
from tests.fidelity_samples import CONFIRMED, fidelity_payload
from tests.frontend_helpers import JOB_TEXT, PDF, PDF_OUT, FakeBackend, analysis_body, optimize_body
from tests.test_frontend_app import button, ready, texts
from tests.test_frontend_editor_app import REVIEW, key
from tests.test_frontend_results_app import RESULTS, downloads

JOB = 2
BOX = "Include references in the PDF"
LABEL = "I have this skill"
SECTIONS = (
    "education", "work_experience", "projects", "leadership_and_volunteering", "skills",
    "certifications", "languages", "references",
)  # fmt: skip


def state_of(at: AppTest) -> flow.State:
    return cast(flow.State, at.session_state)


def reword(text: str) -> str:
    return text.replace("Built", "Developed").replace("Cut ", "Reduced ")


def backend_for(payload: dict[str, Any]) -> FakeBackend:
    backend = FakeBackend()
    backend.parse_answer = lambda: httpx2.Response(200, json=payload)
    gap = {"requirement": CONFIRMED, "kind": "mandatory", "closest": "Docker", "similarity": 0.4}
    analysis = analysis_body(60, "YELLOW", missing=[CONFIRMED], gaps=[gap])
    backend.analyze_answer = lambda: httpx2.Response(200, json=analysis)

    def tailor() -> httpx2.Response:
        """The fake backend's optimizer: it rewrites the bullet points of the CV it was sent."""
        sent = backend.optimize_bodies[-1]["cv"]
        tailored = copy.deepcopy(sent)
        tailored["summary"] = reword(sent["summary"])
        for position in tailored["work_experience"]:
            position["bullet_points"] = [reword(b) for b in position["bullet_points"]]
        body = optimize_body(fallback_items=0)
        body["outcome"]["cv"] = tailored
        return httpx2.Response(200, json=body)

    backend.optimize_answer = tailor
    return backend


def stored_cv() -> dict[str, Any]:
    """The CV as the backend answers it: every field of the schema, in its normal form."""
    return CV.model_validate(fidelity_payload()).model_dump(mode="json")


def checkbox(at: AppTest, tab: int, label: str) -> list[Any]:
    return [c for c in at.tabs[tab].checkbox if c.label == label]


def test_the_whole_flow_from_the_upload_to_the_pdf(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = stored_cv()
    backend = backend_for(payload)
    at = ready(monkeypatch, backend)

    with forbid_disk_writes():
        # 1. upload and parse
        at.file_uploader[0].upload("cv.pdf", PDF, "application/pdf").run()
        button(at, "Parse CV").click().run()
        assert not at.exception
        assert state_of(at)[flow.PARSED_CV] == payload

        # 2. review: correct a detail and confirm; nothing else of the CV moves
        name = at.tabs[REVIEW].text_input(key=key(at, "contact", "full_name"))
        name.set_value("Ayşe Yılmaz Test")
        button(at, "Confirm & Continue").click().run()
        assert not at.exception and flow.cv_reviewed(state_of(at))
        reviewed = state_of(at)[flow.PARSED_CV]
        assert reviewed["contact"]["full_name"] == "Ayşe Yılmaz Test"
        for section in (*SECTIONS, "summary"):
            assert reviewed[section] == payload[section], section

        # 3. match: analyze, tick the one skill the person really has
        at.tabs[JOB].text_area[0].set_value(JOB_TEXT).run()
        button(at, "Analyze Match").click().run()
        assert not at.exception and flow.match_results(state_of(at)) is not None
        boxes = checkbox(at, JOB, LABEL)
        assert len(boxes) == 1 and boxes[0].value is False
        assert "Kubernetes" not in state_of(at)[flow.PARSED_CV]["skills"]["technical_skills"]
        boxes[0].check()
        button(at, "Add the ticked items and update the score").click().run()
        assert not at.exception and len(backend.analyze_bodies) == 2
        confirmed = state_of(at)[flow.PARSED_CV]["skills"]
        assert confirmed["user_attested"] == [CONFIRMED]
        assert backend.analyze_bodies[1]["cv"]["skills"]["user_attested"] == [CONFIRMED]

        # 4. optimize: every section comes back, the confirmed skill is named as such
        button(at, "Optimize My CV").click().run()
        assert not at.exception
        result = flow.optimized(state_of(at))
        assert result is not None and result.status == "optimized"
        sent = backend.optimize_bodies[0]["cv"]
        assert sent["skills"]["user_attested"] == [CONFIRMED]
        for section in SECTIONS:
            assert result.cv[section], section
        assert result.cv["references"] == payload["references"]  # never rewritten
        assert result.cv["summary"].startswith("Developed payment APIs")
        info = " ".join(texts(at.tabs[RESULTS].info)).replace("\\", "").replace("**", "")
        assert "Confirmed by you: Kubernetes." in info
        shown = (
            " ".join(
                [e.label for e in at.tabs[RESULTS].expander]
                + texts(at.tabs[RESULTS].caption)
                + texts(at.tabs[RESULTS].markdown)
            )
            .replace("\\", "")
            .replace("**", "")
        )
        assert "Leadership and volunteering" in shown and "Projects" in shown
        assert "Team lead, Prof. Example Person | 2020-02 – 2020-06" in shown
        assert "References (2): printed exactly as you wrote them" in shown

        # 5. the PDF: references in by default, out when the person turns them off
        button(at, "Prepare ATS PDF").click().run()
        assert not at.exception
        assert backend.render_bodies[-1]["include_references"] is True
        assert backend.render_bodies[-1]["cv"] == result.cv
        assert "Download ATS PDF" in [d.proto.label for d in downloads(at)]
        assert at.session_state[flow.PDF_BYTES] == PDF_OUT

        checkbox(at, REVIEW, BOX)[0].uncheck().run()
        assert any("choices changed" in t for t in texts(at.tabs[RESULTS].info))
        assert "Download ATS PDF" not in [d.proto.label for d in downloads(at)]
        button(at, "Prepare ATS PDF").click().run()
        assert backend.render_bodies[-1]["include_references"] is False
        assert backend.render_bodies[-1]["cv"] == result.cv  # the same CV, only the flag differs
        assert "Download ATS PDF" in [d.proto.label for d in downloads(at)]

    # 6. leaving clears all of it
    next(b for b in at.sidebar.button if "Sign out" in b.label).click().run()
    state = state_of(at)
    assert state[flow.PARSED_CV] is None and state[flow.OPTIMIZED] is None
    assert state[flow.PDF_BYTES] is None and state[flow.INCLUDE_REFERENCES] is True
    assert not at.exception and re.search("sign in", " ".join(texts(at.info)), re.IGNORECASE)


def test_the_same_flow_without_a_confirmed_skill_adds_nothing_to_the_cv(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = stored_cv()
    backend = backend_for(payload)
    at = ready(monkeypatch, backend)
    at.file_uploader[0].upload("cv.pdf", PDF, "application/pdf").run()
    button(at, "Parse CV").click().run()
    at.tabs[JOB].text_area[0].set_value(JOB_TEXT).run()
    button(at, "Analyze Match").click().run()

    button(at, "Optimize My CV").click().run()  # the person ticked nothing

    sent = backend.optimize_bodies[0]["cv"]
    assert sent == payload  # not one skill was added on the person's behalf
    result = flow.optimized(state_of(at))
    assert result is not None and "Kubernetes" not in result.cv["skills"]["technical_skills"]
    assert not [t for t in texts(at.tabs[RESULTS].info) if "Confirmed by you" in t]
