"""Live evaluation of the whole pipeline on the golden set, with the real models.

Skipped by default. Run with ``pytest --live tests/live/test_scoring_golden_live.py -s`` after
putting OPENAI_API_KEY in your local .env, and calibrate the matching threshold first
(``python -m scripts.calibrate_matching``). The run parses the 15 postings with the language
model (15 short requests) and embeds the skills: a few cents.

The offline evaluation proves the formula. This one measures everything around it: whether the
language model extracts the requirements, whether the embedding model matches the synonyms, and
whether the threshold keeps look-alikes apart. If it fails, read the printed report before
touching the formula: the first suspect is the matching threshold or the parsing prompt.
"""

import pytest

from tests.golden_set.evaluation import evaluate_golden_set, render_report
from tests.golden_set.loader import bundled_golden_set
from tests.golden_set.scoring_adapter import live_matcher

pytestmark = [pytest.mark.live, pytest.mark.anyio]


async def test_the_real_pipeline_scores_the_golden_set_as_labelled() -> None:
    report = await evaluate_golden_set(bundled_golden_set(), live_matcher())

    text = "\n".join(render_report(report))
    print("\n" + text)  # shown with -s, and always when the test fails
    assert report.status_accuracy is not None and report.status_accuracy >= 0.8, text
    assert (
        report.missing_skill_precision is not None and report.missing_skill_precision >= 0.8
    ), text
    assert report.missing_skill_recall is not None and report.missing_skill_recall >= 0.8, text


async def test_a_complete_mismatch_never_scores_above_the_cap() -> None:
    mismatches = ["mismatch-chef-vs-data-scientist", "mismatch-accountant-vs-devops-en"]

    report = await evaluate_golden_set(bundled_golden_set(), live_matcher(), only=mismatches)

    for result in report.results:
        assert result.observed is not None and result.observed.score <= 20, result.problems
