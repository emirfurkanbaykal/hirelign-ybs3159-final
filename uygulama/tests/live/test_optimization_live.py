"""Live evaluation of the optimization prompt with the real language model.

Skipped by default. Run with ``pytest --live tests/live/test_optimization_live.py -s`` after putting
OPENAI_API_KEY in your local .env. Each case is one short request (a few cents in total).

The unit tests prove the flow and the checks with a scripted model. What only the real model can
show is whether the prompt works: whether it rewrites in STAR style with strong verbs, uses the
posting's terminology, keeps its hands off the skills the candidate lacks, and invents nothing.
The optimizer rejects an answer that breaks the checked rules (and retries), so a result that
comes back has passed them. Read the printed before/after pairs: tone and truthfulness of the
wording are for a human to judge.
"""

import pytest

from app.core.config import load_settings
from app.services.llm import build_llm_provider
from app.services.optimization import build_cv_tailor
from tests.golden_set.loader import bundled_golden_set
from tests.golden_set.scoring_adapter import LabelsJobParser
from tests.test_decision_messages import golden_decisions

pytestmark = [pytest.mark.live, pytest.mark.anyio]

CASES = [
    "partial-backend-missing-kubernetes-en",
    "partial-hr-missing-labor-law-tr",
    "cross-language-ml-engineer-tr-en",
    "perfect-backend-python-en",
]


@pytest.mark.parametrize("case_id", CASES)
async def test_the_real_model_tailors_the_cv_without_inventing_anything(case_id: str) -> None:
    settings = load_settings()
    tailor = build_cv_tailor(settings, build_llm_provider(settings))
    golden = bundled_golden_set()
    case = golden.case(case_id)
    job = await LabelsJobParser(golden).parse(case.job.description)
    scoring = (await golden_decisions())[case_id][0]

    outcome = await tailor.tailor(case.cv, job, scoring, language="en")
    print(f"\n=== {case_id}: {outcome.status} after {outcome.attempts} attempt(s) ===")
    assert outcome.status == "optimized", outcome.warning
    result = outcome.optimized
    assert result is not None

    print(f"  (lacking: {scoring.missing_critical_skills})")
    changed = 0
    for position, rewritten in zip(case.cv.work_experience, result.work_experience, strict=True):
        for bullet in rewritten.bullet_points:
            before = " / ".join(position.bullet_points[i] for i in bullet.source_bullets)
            changed += before != bullet.text
            print(f"  before: {before}\n  after:  {bullet.text}  {bullet.keywords_used}")
    assert changed > 0, "the model returned every bullet unchanged"
