"""The ATS round trip with the real language model reading the text of the PDF.

Skipped by default. Run with ``pytest --live tests/live/test_ats_roundtrip_live.py -s`` after
putting OPENAI_API_KEY in your local .env, and with the PDF engine installed. Each case is one
short request.

The unit round trip proves that the text of the PDF holds everything, in order, in a form a careful
reader can take apart. This one asks the question that only the real model can answer: does the
S1-3 parser, reading the same text, give back the same CV? The model is free to phrase a field in
its own way, so the assertions are the ones the product depends on (no skill, job title, date or
bullet point lost, nothing invented); the full differences are printed for you to read.
"""

import asyncio
from typing import Any

import pytest

from app.core.config import load_settings
from app.schemas.cv import CV
from app.services.cv import build_cv_parser
from app.services.llm import build_llm_provider
from app.services.pdf import build_pdf_extractor
from app.services.rendering import HarvardHtmlRenderer, PdfResumeRenderer, WeasyPrintConverter
from tests.integration.corpus import EXAMPLES
from tests.integration.roundtrip import diff_cv, reading_order_problems
from tests.pdf_engine import real_engine

pytestmark = pytest.mark.live

CASES = ["mock-en", "turkish-mock", "edge:commas-in-names", "golden:perfect-backend-python-en:en"]


async def _trip(data: dict[str, Any], language: Any) -> tuple[CV, str, CV]:
    real_engine()
    settings = load_settings()
    cv = CV.model_validate(data)
    pdf = (
        await PdfResumeRenderer(HarvardHtmlRenderer(), WeasyPrintConverter()).render_pdf(
            cv, language=language
        )
    ).getvalue()
    document = await build_pdf_extractor(settings).extract(pdf)
    parsed = await build_cv_parser(settings, build_llm_provider(settings)).parse(document.full_text)
    return cv, document.full_text, parsed


def skills_of(cv: CV) -> set[str]:
    return {skill.casefold() for skill in (*cv.skills.technical_skills, *cv.skills.soft_skills)}


@pytest.mark.parametrize("case_id", CASES)
def test_the_real_parser_gets_the_same_cv_back_from_the_pdf_text(case_id: str) -> None:
    case = EXAMPLES[case_id]

    before, text, after = asyncio.run(_trip(case.data, case.language))

    print(f"\n=== {case_id}: differences found by the real model ===")
    print("\n".join(diff_cv(before, after)) or "none")
    assert reading_order_problems(text, before, case.language) == []
    assert skills_of(after) >= skills_of(before), "a skill was lost"
    assert not skills_of(after) - skills_of(before), "a skill was invented"
    assert [w.job_title for w in after.work_experience] == [
        w.job_title for w in before.work_experience
    ]
    assert [(w.start_date, w.end_date) for w in after.work_experience] == [
        (w.start_date, w.end_date) for w in before.work_experience
    ]
    assert [w.bullet_points for w in after.work_experience] == [
        w.bullet_points for w in before.work_experience
    ]
