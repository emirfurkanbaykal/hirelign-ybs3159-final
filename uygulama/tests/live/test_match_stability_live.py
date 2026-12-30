"""Live check of the matching's stability, with the real model and embeddings (S8-1).

Skipped by default. Run with ``pytest --live tests/live/test_match_stability_live.py -s`` after
putting OPENAI_API_KEY in your local .env. The CV and the posting are synthetic. A run makes about
5 + 5 analyses of a few model calls each: a few cents.

What it measures is the thing the manual runs showed: the same CV and the same posting gave 40, 0,
27, 98 and 79. The first test runs the analysis with no memory of postings, so the spread it prints
is the model's own: read it before changing the judge. The second turns the memory on: the posting
is read once and the CV side is the same on every run, so the spread must be small. The third is
the near-match failure set (S8-2).
"""

import statistics

import pytest

from app.core.config import load_settings
from app.schemas.cv import CV
from app.services.embeddings import build_embedding_provider
from app.services.job_posting import ReadingCache
from app.services.llm import build_llm_provider
from app.services.match import build_match_analyzer
from tests.job_samples import ENGLISH_POSTING_WITH_BOILERPLATE
from tests.match_failures import NEAR_MATCHES, NearMatch
from tests.optimization_samples import sample_cv

pytestmark = [pytest.mark.live, pytest.mark.anyio]

RUNS = 5
MAX_SPREAD_WITH_THE_MEMORY = 5  # the CV side is the judge and the normalizer: a few points at most
MAX_SPREAD_WITHOUT = 25  # the model's own spread: a bound to notice a collapse, not a promise


async def scores(cv: CV, job_text: str, cache: ReadingCache | None) -> list[int]:
    settings = load_settings()
    llm = build_llm_provider(settings)
    embeddings = build_embedding_provider(settings)
    found: list[int] = []
    for _ in range(RUNS):
        analyzer = build_match_analyzer(settings, llm, embeddings, posting_cache=cache)
        found.append((await analyzer.analyze(cv, job_text)).scoring.score)
    return found


def report(name: str, found: list[int]) -> None:
    print(
        f"\n{name}: {found} min={min(found)} max={max(found)} "
        f"spread={max(found) - min(found)} mean={statistics.mean(found):.1f}"
    )


async def test_the_spread_of_the_scores_without_the_memory() -> None:
    found = await scores(sample_cv(), ENGLISH_POSTING_WITH_BOILERPLATE, None)

    report("no memory of postings", found)
    assert max(found) - min(found) <= MAX_SPREAD_WITHOUT, found


async def test_the_spread_of_the_scores_with_the_memory() -> None:
    cache = ReadingCache(max_entries=8, ttl_seconds=600)

    found = await scores(sample_cv(), ENGLISH_POSTING_WITH_BOILERPLATE, cache)

    report("with the memory of postings", found)
    assert len(cache) == 1
    assert max(found) - min(found) <= MAX_SPREAD_WITH_THE_MEMORY, found


@pytest.mark.xfail(reason="S8-2: the near matches of the failure set", strict=False)
@pytest.mark.parametrize("case", NEAR_MATCHES, ids=[case.requirement for case in NEAR_MATCHES])
async def test_the_near_matches_of_the_failure_set(case: NearMatch) -> None:
    settings = load_settings()
    llm = build_llm_provider(settings)
    cv = sample_cv(skills={"technical_skills": [case.cv_skill], "soft_skills": []})
    posting = f"Data Analyst\n\nRequirements\n- {case.requirement}\n- Python\n"
    analyzer = build_match_analyzer(settings, llm, build_embedding_provider(settings))

    result = (await analyzer.analyze(cv, posting)).scoring

    matched = case.requirement not in result.missing_critical_skills
    assert matched is case.should_match, case.why
