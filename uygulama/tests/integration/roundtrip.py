"""The ATS round trip: CV JSON -> Jinja2 HTML -> WeasyPrint PDF -> S1-1 text -> S1-3 -> CV.

Everything happens in memory (``io.BytesIO`` and ``bytes``): no file, no external storage.
The PDF is
the real PDF the application makes, the text is what the real extractor (S1-1) finds in it, and the
parser is the real S1-3 parser, whose only replacement is the language model: ``TextReadingLLM``
reads the text with the reference reader instead of calling an API (the live test uses the real
model).
"""

import asyncio
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings
from app.core.exceptions import BaseAppException
from app.core.llm import LLMParsingError, LLMResult
from app.core.phrasing import Language
from app.schemas.cv import CV
from app.schemas.document import ExtractedDocument
from app.services.cv import build_cv_parser
from app.services.cv.prompts import BEGIN_MARKER, END_MARKER
from app.services.pdf import build_pdf_extractor
from app.services.rendering import HarvardHtmlRenderer, PdfResumeRenderer, WeasyPrintConverter
from tests.fakes import FakeLLMProvider
from tests.integration.ats_reader import UnreadableText, read_cv_text
from tests.pdf_engine import real_engine

SETTINGS = Settings(
    _env_file=None,
    environment="test",
    cors_allowed_origins="http://localhost:8501",
    openai_api_key=None,
)

HEADINGS: dict[str, dict[str, str]] = {
    "en": {
        "summary": "SUMMARY", "education": "EDUCATION", "experience": "PROFESSIONAL EXPERIENCE",
        "projects": "PROJECTS", "skills": "SKILLS", "certifications": "CERTIFICATIONS",
        "languages": "LANGUAGES",
    },
    "tr": {
        "summary": "ÖZET", "education": "EĞİTİM", "experience": "DENEYİM", "projects": "PROJELER",
        "skills": "BECERİLER", "certifications": "SERTİFİKALAR", "languages": "DİLLER",
    },
}  # fmt: skip


class TextReadingLLM(FakeLLMProvider):
    """A language model that reads the CV text in the message with the reference ATS reader."""

    model_name = "reference-ats-reader"

    async def generate_structured(self, *, system: str, user: str, schema: type[Any]) -> Any:
        self.calls.append(("generate_structured", system, user, schema))
        text = user.split(BEGIN_MARKER + "\n", 1)[1].split("\n" + END_MARKER, 1)[0]
        # An unreadable text is not an LLM refusal: let it surface with its reason.
        data = read_cv_text(text)
        try:
            content = schema.model_validate({"is_cv": True, "cv": data})
        except ValueError as error:
            raise LLMParsingError(f"the read CV does not follow the schema: {error}") from None
        return LLMResult(content=content, model=self.model_name, attempts=1, latency_ms=0)


@dataclass(frozen=True)
class RoundTrip:
    """Every stage of one round trip."""

    cv_in: CV
    language: Language
    pdf: bytes
    document: ExtractedDocument
    cv_out: CV
    llm: TextReadingLLM

    @property
    def text(self) -> str:
        return self.document.full_text


async def round_trip(
    source: CV | dict[str, Any] | str,
    language: Language = "en",
    *,
    html_renderer: HarvardHtmlRenderer | None = None,
) -> RoundTrip:
    """CV (object, dict or JSON text) -> PDF in memory -> text -> parsed CV."""
    real_engine()  # skips the test where the PDF engine cannot be loaded (see tests/pdf_engine.py)
    if isinstance(source, CV):
        cv = source
    elif isinstance(source, str):
        cv = CV.model_validate_json(source)
    else:
        cv = CV.model_validate(source)
    renderer = PdfResumeRenderer(html_renderer or HarvardHtmlRenderer(), WeasyPrintConverter())
    pdf = (await renderer.render_pdf(cv, language=language)).getvalue()
    document = await build_pdf_extractor(SETTINGS).extract(pdf)
    llm = TextReadingLLM()
    parsed = await build_cv_parser(SETTINGS, llm).parse(document.full_text)
    return RoundTrip(cv, language, pdf, document, parsed, llm)


# --- comparing -------------------------------------------------------------------------------


def _plain(value: Any) -> Any:
    """``value`` without empty parts and with single spaces, so that only content is compared."""
    if isinstance(value, dict):
        cleaned = {key: _plain(item) for key, item in value.items()}
        return {key: item for key, item in cleaned.items() if item not in (None, [], {}, "")}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, str):
        return " ".join(value.split())
    return value


def _diff(expected: Any, actual: Any, path: str, out: list[str]) -> None:
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in sorted(expected.keys() | actual.keys()):
            if key not in actual:
                out.append(f"{path}.{key}: lost (expected {expected[key]!r})")
            elif key not in expected:
                out.append(f"{path}.{key}: appeared from nowhere ({actual[key]!r})")
            else:
                _diff(expected[key], actual[key], f"{path}.{key}", out)
    elif isinstance(expected, list) and isinstance(actual, list):
        for index in range(max(len(expected), len(actual))):
            if index >= len(actual):
                out.append(f"{path}[{index}]: lost (expected {expected[index]!r})")
            elif index >= len(expected):
                out.append(f"{path}[{index}]: appeared from nowhere ({actual[index]!r})")
            else:
                _diff(expected[index], actual[index], f"{path}[{index}]", out)
    elif expected != actual:
        out.append(f"{path}: expected {expected!r}, got {actual!r}")


def diff_cv(expected: CV, actual: CV) -> list[str]:
    """Every difference between two CVs: lost, invented, changed or reordered content."""
    out: list[str] = []
    _diff(
        _plain(expected.model_dump(mode="json")), _plain(actual.model_dump(mode="json")), "cv", out
    )
    return out


# --- the reading order -----------------------------------------------------------------------


def expected_order(cv: CV, language: Language) -> list[str]:
    """What must appear in the text, in this order: headings, names, titles, bullets, skills..."""
    headings = HEADINGS[language]
    c = cv.contact
    out = [
        x
        for x in (
            c.full_name,
            c.email,
            c.phone,
            c.location,
            c.linkedin_url,
            c.github_url,
            c.website_url,
        )
        if x
    ]
    if cv.summary:
        out += [headings["summary"], cv.summary]
    if cv.education:
        out.append(headings["education"])
    for e in cv.education:
        out += [
            x for x in (e.institution, e.location, e.degree, e.field_of_study, e.gpa) if x
        ] + e.highlights
    if cv.work_experience:
        out.append(headings["experience"])
    for w in cv.work_experience:
        out += [x for x in (w.company, w.location, w.job_title) if x] + w.bullet_points
    if cv.projects:
        out.append(headings["projects"])
    for p in cv.projects:
        out += (
            [p.name, *p.technologies] + [x for x in (p.url, p.description) if x] + p.bullet_points
        )
    if cv.skills.technical_skills or cv.skills.soft_skills:
        out += [headings["skills"], *cv.skills.technical_skills, *cv.skills.soft_skills]
    if cv.certifications:
        out.append(headings["certifications"])
    for k in cv.certifications:
        out += [x for x in (k.name, k.issuer) if x]
    if cv.languages:
        out.append(headings["languages"])
    for lang in cv.languages:
        out += [x for x in (lang.name, lang.proficiency) if x]
    return [" ".join(item.split()) for item in out]


def reading_order_problems(text: str, cv: CV, language: Language) -> list[str]:
    """What is missing from ``text`` or out of order (each item must follow the one before)."""
    flat = " ".join(text.split())
    problems: list[str] = []
    position = 0
    for snippet in expected_order(cv, language):
        found = flat.find(snippet, position)
        if found < 0:
            elsewhere = flat.find(snippet)
            problems.append(
                f"{snippet[:60]!r} is "
                + ("out of order" if elsewhere >= 0 else "missing from the text")
            )
            continue
        position = found + len(snippet)
    return problems


def problems_of(trip: RoundTrip) -> list[str]:
    """Everything that went wrong on the way: lost or changed content, a bad order, warnings."""
    return [
        *diff_cv(trip.cv_in, trip.cv_out),
        *reading_order_problems(trip.text, trip.cv_in, trip.language),
        *(f"the extractor warns: {warning}" for warning in trip.document.warnings),
    ]


def audit(
    source: CV | dict[str, Any] | str,
    language: Language = "en",
    *,
    html_renderer: HarvardHtmlRenderer | None = None,
) -> list[str]:
    """Run the round trip and list every problem (a CV that cannot be read is one too)."""
    try:
        trip = asyncio.run(round_trip(source, language, html_renderer=html_renderer))
    except (UnreadableText, BaseAppException) as error:
        return [f"cannot be read back: {error}"]
    return problems_of(trip)
