"""Live evaluation of the cover letter prompt with the real language model.

Skipped by default. Run with ``pytest --live tests/live/test_cover_letter_live.py -s`` after
putting OPENAI_API_KEY in your local .env. Each case is one short request.

The unit tests prove the loop and the checks with a scripted model. What only the real model can
show is whether the prompt works: whether the letter is direct and professional, whether it ties the
strongest skills to what the CV shows, and whether it stays free of clichés. The service rejects
a letter that breaks the checked rules (and retries), so a letter that comes back has passed them.
Read the printed letters: tone and persuasiveness are for a human to judge.
"""

import pytest

from app.core.config import load_settings
from app.services.cover_letter import build_cover_letter_service
from app.services.llm import build_llm_provider
from tests.golden_set.loader import bundled_golden_set
from tests.golden_set.scoring_adapter import LabelsJobParser
from tests.test_decision_messages import golden_decisions

pytestmark = [pytest.mark.live, pytest.mark.anyio]

CASES = [
    ("partial-backend-missing-kubernetes-en", "Acme Corp", "en"),
    ("partial-hr-missing-labor-law-tr", None, "tr"),
    ("cross-language-ml-engineer-tr-en", "Initech GmbH", "en"),
]


@pytest.mark.parametrize(("case_id", "company", "language"), CASES)
async def test_the_real_model_writes_a_clean_three_paragraph_letter(
    case_id: str, company: str | None, language: str
) -> None:
    settings = load_settings()
    writer = build_cover_letter_service(settings, build_llm_provider(settings))
    golden = bundled_golden_set()
    case = golden.case(case_id)
    job = await LabelsJobParser(golden).parse(case.job.description)
    scoring = (await golden_decisions())[case_id][0]

    result = await writer.write(
        case.cv, job, scoring, company_name=company, language=language  # type: ignore[arg-type]
    )

    print(f"\n=== {case_id}: {result.status} after {result.attempts} attempt(s) ===")
    assert result.letter is not None
    print(result.letter.content)
    assert result.status == "generated", result.warning
    assert len(result.letter.paragraphs) == 3
    if company:
        assert company in result.letter.content
    assert job.job_title is not None and job.job_title in result.letter.content
