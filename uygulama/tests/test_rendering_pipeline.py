"""The optimized CV of the pipeline renders: what the optimizer produced is what the page shows."""

import pytest

from app.services.rendering import build_harvard_renderer
from tests.html_tools import parse
from tests.test_optimization_pipeline import Faithful
from tests.test_pipeline_cover_letter import CV_, JOB, pipeline

pytestmark = pytest.mark.anyio


async def test_the_optimized_cv_is_rendered_with_its_rewritten_bullets_and_surfaced_skills() -> (
    None
):
    outcome = await pipeline(Faithful(), None).run(CV_, JOB, language="en")
    assert (
        outcome.tailoring.status == "optimized" and "pytest" in outcome.cv.skills.technical_skills
    )

    document = parse(build_harvard_renderer().render_html(outcome.cv))
    text = " ".join(document.body_text().split())

    for position in outcome.cv.work_experience:
        for bullet in position.bullet_points:
            assert " ".join(bullet.split()) in text
    assert any(
        line.startswith("Technical skills:") and "pytest" in line for line in document.of("li")
    )
    assert document.errors == []
