"""S7-7, the golden test: a synthetic full CV goes through parse, match, optimize and the PDF.

The real application and the real services run: the PDF reader, the parser, the scoring, the
tailoring loop with its validators, the preservation check, the Harvard template and the PDF
engine. Only the language model and the embeddings are fakes (no OpenAI key is needed): the model
"reads" the CV and "rewrites" its bullet points the way a faithful one does. What is checked is
what the PDF says: every number, every date, every section and every value of the original CV is
found in it (the references too, unless the person turned them off).

It also holds the regression test of the bug that started sprint 7: a summary of bullet points
printed inline, and a leadership section, references and project dates that vanished.
"""

import io
import re
from dataclasses import dataclass
from typing import Any

import pdfplumber
import pytest
from fastapi.testclient import TestClient

from app.schemas.cv import CV
from app.schemas.cv_extraction import CVExtraction
from tests.cv_samples import extraction_answer
from tests.fidelity_samples import CONFIRMED, SUMMARY_POINTS, confirm, fidelity_payload
from tests.match_helpers import (
    ANALYZE,
    GOOD_JOB_TEXT,
    OPTIMIZE,
    make_match_app,
    model_answers,
)
from tests.optimization_samples import answer_dict, rewrite_all
from tests.pdf_engine import real_engine
from tests.pdf_factory import text_pdf

PARSE = "/api/v1/cv/parse"
RENDER = "/api/v1/cv/render"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
HEADINGS = [
    "SUMMARY",
    "EDUCATION",
    "PROFESSIONAL EXPERIENCE",
    "PROJECTS",
    "LEADERSHIP AND VOLUNTEERING",
    "SKILLS",
    "CERTIFICATIONS",
    "LANGUAGES",
    "REFERENCES",
]
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
DATE = re.compile(r"^(\d{4})(?:-(\d{2}))?$")
REFERENCE_VALUES = ["Ada Example", "ada.example@example.com", "+90 555 000 00 01", "Ben Sample"]


def reword(text: str) -> str:
    """What a faithful model does: other verbs, the same facts and numbers."""
    return text.replace("Built", "Developed").replace("Cut ", "Reduced ").replace("Led ", "Led, ")


# --- what the original CV says -----------------------------------------------------------


def strings(value: Any, key: str = "") -> list[str]:
    """Every text of a CV (a JSON value) that is not a date, a link or a copy of another text."""
    if isinstance(value, str):
        return [] if key.endswith("date") or key in {"date", "url"} else [value]
    if isinstance(value, dict):
        return [
            text
            for name, item in value.items()
            if name not in {"user_attested", "links"}
            for text in strings(item, name)
        ]
    if isinstance(value, list):
        return [text for item in value for text in strings(item, key)]
    return []


def dates(value: Any, key: str = "") -> list[str]:
    if isinstance(value, str):
        return [value] if key.endswith("date") or key == "date" else []
    if isinstance(value, dict):
        return [text for name, item in value.items() for text in dates(item, name)]
    if isinstance(value, list):
        return [text for item in value for text in dates(item, key)]
    return []


def written(date: str) -> str | None:
    """How the template writes a date: ``2022-09`` as ``Sep 2022``, ``2022`` as ``2022``."""
    if date.strip().lower() == "present":
        return "Present"
    if match := re.match(r"^(\d{2})/(\d{4})$", date):  # the schema stores 03/2022 as 2022-03
        return f"{MONTHS[int(match.group(1)) - 1]} {match.group(2)}"
    match = DATE.match(date)
    if match is None:
        return None
    return f"{MONTHS[int(match.group(2)) - 1]} {match.group(1)}" if match.group(2) else date


def flat(text: str) -> str:
    return " ".join(text.split())


# --- the run ------------------------------------------------------------------------------


@dataclass
class Run:
    original: dict[str, Any]  # what the person has on file (with the confirmed skill)
    parsed: dict[str, Any]
    optimized: dict[str, Any]
    tailoring: dict[str, Any]
    optimize_prompts: list[str]
    pdf: str  # the text of the PDF, references included
    pdf_without_references: str


def pdf_text(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def source_pdf(payload: dict[str, Any]) -> bytes:
    """A real PDF with the CV's text in it, the file the person uploads."""
    return text_pdf([[flat(text) for text in strings(payload)][:60]])


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> Run:
    real_engine()  # the PDF engine is part of what is checked: skip where it cannot load
    payload = fidelity_payload()
    confirmed = confirm(payload)
    cv = CV.model_validate(confirmed)
    answers = model_answers(
        tailor=[answer_dict(rewrite_all(cv, reword))],
    )
    answers[CVExtraction] = [extraction_answer(payload)]
    with pytest.MonkeyPatch.context() as patch:
        match = make_match_app(tmp_path_factory.mktemp("fidelity"), patch, answers)
        with TestClient(match.app) as client:
            parsed = client.post(
                PARSE,
                files={"file": ("cv.pdf", source_pdf(payload), "application/pdf")},
                headers=match.headers,
            )
            assert parsed.status_code == 200, parsed.text
            # The person ticks a skill the posting asks for (the page does exactly this).
            on_file = confirm(parsed.json())
            analyzed = client.post(
                ANALYZE,
                json={"cv": on_file, "job_text": GOOD_JOB_TEXT, "language": "en"},
                headers=match.headers,
            )
            assert analyzed.status_code == 200, analyzed.text
            assert analyzed.json()["optimization_allowed"] is True
            optimized = client.post(
                OPTIMIZE,
                json={"cv": on_file, "job": analyzed.json()["job"], "language": "en"},
                headers=match.headers,
            )
            assert optimized.status_code == 200, optimized.text
            outcome = optimized.json()["outcome"]

            def render(include: bool | None) -> str:
                body: dict[str, Any] = {"cv": outcome["cv"], "language": "en"}
                if include is not None:
                    body["include_references"] = include
                answer = client.post(RENDER, json=body, headers=match.headers)
                assert answer.status_code == 200, answer.text
                return pdf_text(answer.content)

            return Run(
                original=on_file,
                parsed=parsed.json(),
                optimized=outcome["cv"],
                tailoring=outcome["tailoring"],
                optimize_prompts=[p for name, p in match.llm.prompts if name == "OptimizedCV"],
                pdf=render(None),
                pdf_without_references=render(False),
            )


# === the chain keeps everything =======================================================


def test_the_chain_ran_for_real_and_the_rewrite_was_accepted(run: Run) -> None:
    assert run.tailoring["status"] == "optimized"
    assert run.tailoring["fallback_items"] == 0
    assert run.optimized["summary"] != run.original["summary"]  # it really was rewritten
    assert "Developed payment APIs" in run.optimized["summary"]


def test_parsing_keeps_every_section_of_the_cv(run: Run) -> None:
    payload = fidelity_payload()
    for key in (
        "work_experience", "education", "projects", "certifications", "languages",
        "leadership_and_volunteering", "references",
    ):  # fmt: skip
        assert len(run.parsed[key]) == len(payload[key]), key
    assert run.parsed["summary"] == payload["summary"]
    assert run.parsed["projects"][0]["role"] == "Team lead"
    assert run.parsed["projects"][0]["start_date"] == "2020-02"


def test_the_optimized_cv_has_every_section_of_the_original(run: Run) -> None:
    for key, value in run.original.items():
        if value:
            assert run.optimized.get(key), key
    for key in ("work_experience", "education", "projects", "certifications", "languages"):
        assert len(run.optimized[key]) == len(run.original[key]), key


def test_what_is_not_rewritten_is_the_original_exactly(run: Run) -> None:
    for key in (
        "contact", "education", "certifications", "languages", "projects",
        "leadership_and_volunteering", "references",
    ):  # fmt: skip
        assert run.optimized[key] == run.original[key], key
    assert run.optimized["skills"] == run.original["skills"]


def test_the_references_never_went_to_the_model(run: Run) -> None:
    assert run.optimize_prompts
    for prompt in run.optimize_prompts:
        for value in REFERENCE_VALUES:
            assert value not in prompt


def test_the_confirmed_skill_is_listed_and_written_about_nowhere(run: Run) -> None:
    assert CONFIRMED in run.optimized["skills"]["technical_skills"]
    assert run.optimized["skills"]["user_attested"] == [CONFIRMED]
    sentences = [
        run.optimized["summary"],
        *[b for p in run.optimized["work_experience"] for b in p["bullet_points"]],
    ]
    assert not [s for s in sentences if CONFIRMED.lower() in s.lower()]
    for prompt in run.optimize_prompts:  # the model is not shown the skill in the CV it reads
        block = prompt.split("=====BEGIN CANDIDATE CV=====")[1].split("=====END CANDIDATE CV")[0]
        assert CONFIRMED not in block


# === the PDF says it all ==============================================================


def test_every_section_is_in_the_pdf(run: Run) -> None:
    for heading in HEADINGS:
        assert heading in run.pdf, heading


def test_every_text_of_the_original_cv_is_in_the_pdf(run: Run) -> None:
    text = flat(run.pdf)
    rewritten = {run.original["summary"], *[
        b for p in run.original["work_experience"] for b in p["bullet_points"]
    ]}  # fmt: skip
    missing = [
        s
        for s in strings(run.original)
        if flat(s) not in text
        and s not in rewritten
        and s != run.original["skills"].get("user_attested")
    ]
    assert missing == []


def test_every_number_of_the_original_cv_is_in_the_pdf(run: Run) -> None:
    pdf_numbers = set(NUMBER.findall(run.pdf))
    original_numbers = {n for s in strings(run.original) for n in NUMBER.findall(s)}

    assert original_numbers and original_numbers <= pdf_numbers, original_numbers - pdf_numbers


def test_every_number_the_pdf_has_is_in_the_original_cv(run: Run) -> None:
    allowed = {n for s in strings(run.original) for n in NUMBER.findall(s)}
    allowed |= {n for d in dates(run.original) for n in NUMBER.findall(d)}
    allowed |= {n for d in dates(run.original) for n in NUMBER.findall(written(d) or "")}

    invented = set(NUMBER.findall(run.pdf)) - allowed

    assert invented == set()


def test_every_date_of_the_original_cv_is_in_the_pdf(run: Run) -> None:
    text = flat(run.pdf)
    found = [(d, written(d)) for d in dates(run.original)]

    assert found and all(shown is not None for _, shown in found)
    assert [d for d, shown in found if shown and shown not in text] == []


def test_the_bullet_points_of_the_rewrite_are_in_the_pdf(run: Run) -> None:
    text = flat(run.pdf)
    for position in run.optimized["work_experience"]:
        for bullet in position["bullet_points"]:
            assert flat(bullet) in text


def test_the_skills_of_the_cv_are_all_in_the_pdf(run: Run) -> None:
    text = flat(run.pdf)
    skills = run.original["skills"]

    for skill in [*skills["technical_skills"], *skills["soft_skills"]]:
        assert skill in text
    assert "Languages: Python" in text and f"Other: FastAPI, Terraform, {CONFIRMED}" in text


# === the references can be left out ===================================================


def test_with_the_references_turned_off_only_they_are_missing(run: Run) -> None:
    for value in REFERENCE_VALUES:
        assert value in run.pdf
        assert value not in run.pdf_without_references
    assert "REFERENCES" not in run.pdf_without_references
    for heading in HEADINGS[:-1]:
        assert heading in run.pdf_without_references, heading


def test_with_the_references_off_every_other_text_is_still_there(run: Run) -> None:
    text = flat(run.pdf_without_references)
    reference_texts = {flat(s) for s in strings(run.original["references"])}
    rewritten = {run.original["summary"], *[
        b for p in run.original["work_experience"] for b in p["bullet_points"]
    ]}  # fmt: skip
    expected = [
        s
        for s in strings(run.original)
        if flat(s) not in reference_texts and s not in rewritten
        and s != run.original["skills"].get("user_attested")
    ]  # fmt: skip

    assert [s for s in expected if flat(s) not in text] == []


# === the regression test of the bug that started sprint 7 =============================


def test_the_summary_is_a_list_not_one_line_of_inline_bullets(run: Run) -> None:
    lines = run.pdf.splitlines()
    start = lines.index("SUMMARY") + 1

    points = [line for line in lines[start : start + 3]]

    assert all(line.startswith("• ") for line in points), points
    assert not [line for line in lines if re.search(r"•.*•", line)]  # never two points in a line
    assert [p[2:] for p in points] == [
        "Developed payment APIs used by 20 internal teams.",
        "Reduced hosting costs by 30%.",
        "Led, a team of 4 engineers.",
    ]
    assert len(SUMMARY_POINTS) == 3


def test_the_leadership_section_is_in_the_pdf_with_its_dates(run: Run) -> None:
    text = flat(run.pdf)

    assert "LEADERSHIP AND VOLUNTEERING" in text
    assert "Example Robotics Club" in text
    assert "Vice President | Sep 2018 – Jun 2019" in text
    assert "Organized 3 workshops for 80 students." in text


def test_the_references_are_in_the_pdf_at_the_end(run: Run) -> None:
    last = max(run.pdf.index(h) for h in HEADINGS[:-1])

    assert run.pdf.index("REFERENCES") > last
    assert run.pdf.index("Ada Example") > run.pdf.index("REFERENCES")
    assert "Engineering Manager, Globex Ltd | ada.example@example.com | +90 555 000 00 01" in flat(
        run.pdf
    )


def test_the_projects_show_their_role_and_dates(run: Run) -> None:
    text = flat(run.pdf)

    assert "Bike Demand Forecast" in text
    assert "Team lead, Prof. Example Person | Feb 2020 – Jun 2020" in text
    assert "Open Source Cli" in text and "Mar 2021" in text and "Mar 2021 –" not in text


def test_a_position_keeps_its_subtitle_and_dates(run: Run) -> None:
    text = flat(run.pdf)

    assert "Backend Developer | Sep 2022 – Present" in text
    assert "Platform team | Supervisor: Dr. Example" in text
