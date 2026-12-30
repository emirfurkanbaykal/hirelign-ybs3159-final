"""Run the real matching engine against the golden set (S2-1 skeleton, wired up in S2-5).

This is the regression test the golden set exists for: after any change to the matching
prompts, the embedding model or the scoring formula, run it and compare with the baseline.

It is skipped until the engine exists. To activate it, make the ``golden_matcher`` fixture
return an object with ``async match(cv, job) -> ObservedMatch`` built from the real services
(see ``tests/golden_set/evaluation.py`` for the contract). Like the other live tests it
needs ``--live`` and an API key, because the engine will call the LLM.
"""

import pytest

from tests.golden_set.evaluation import GoldenMatcher, evaluate_golden_set, render_report
from tests.golden_set.loader import bundled_golden_set


@pytest.fixture
def golden_matcher() -> GoldenMatcher:
    """The engine under test. Replace the skip with the real wiring once S2-4/S2-5 exist."""
    pytest.skip("the matching engine (S2-4, S2-5) is not built yet: wire it in here")


@pytest.mark.live
@pytest.mark.anyio
async def test_the_engine_meets_every_golden_set_expectation(golden_matcher: GoldenMatcher) -> None:
    report = await evaluate_golden_set(bundled_golden_set(), golden_matcher)

    assert report.failed == 0, "\n".join(render_report(report))
