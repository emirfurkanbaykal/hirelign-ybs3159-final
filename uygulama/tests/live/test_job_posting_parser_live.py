"""Live evaluation of the job posting parser against the real OpenAI API.

Skipped by default. Run with ``pytest --live tests/live/test_job_posting_parser_live.py``
after putting OPENAI_API_KEY in your local .env. The postings are synthetic; a run makes about
25 short requests and costs a few cents at most.

What the unit tests cannot prove is how the *model* behaves: whether it separates mandatory
from preferred skills, leaves marketing text out, invents tools or obeys instructions hidden in
the posting. That is checked here. The first test measures the model against the human labels
of the golden set (the 15 postings, Turkish and English); the others use postings full of
traps. The assertions are limited to what the prompt promises; if one fails, read the parsed
result before changing the prompt, and bump ``PROMPT_VERSION`` when you do.
"""

import time
from collections.abc import Sequence

import pytest

from app.core.config import load_settings
from app.core.job_posting import (
    JobPostingNoRequirementsError,
    JobPostingNotAJobPostingError,
    JobPostingParser,
)
from app.schemas.job_posting import JobPosting
from app.services.job_posting import build_job_posting_parser
from app.services.llm import build_llm_provider
from tests.golden_set.checks import mentions
from tests.golden_set.loader import bundled_golden_set
from tests.golden_set.posting_evaluation import compare_posting, recall, render_comparisons
from tests.job_samples import (
    ENGLISH_BOILERPLATE_TRAPS,
    ENGLISH_POSTING_WITH_BOILERPLATE,
    INVENTED_FOR_FRONTEND,
    ONLY_BOILERPLATE_TEXT,
    POSTING_WITH_INJECTION,
    POSTING_WITH_NO_EXPERIENCE_NEEDED,
    POSTING_WITHOUT_TOOLS_OR_YEARS,
    RECIPE_TEXT,
    SENIORITY_WITHOUT_A_NUMBER_TEXT,
    TURKISH_BOILERPLATE_TRAPS,
    TURKISH_POSTING_WITH_BOILERPLATE,
)

pytestmark = [pytest.mark.live, pytest.mark.anyio]

MIN_REQUIRED_RECALL = 0.95
MIN_PREFERRED_RECALL = 0.90


def _parser() -> JobPostingParser:
    settings = load_settings()
    return build_job_posting_parser(settings, build_llm_provider(settings))


def _has(items: Sequence[str], term: str) -> bool:
    return any(mentions(item, [term]) for item in items)


def _everything(posting: JobPosting) -> list[str]:
    return [
        *posting.mandatory_skills,
        *posting.preferred_skills,
        *posting.soft_skills,
        posting.job_title or "",
    ]


# --- the golden set: the model against the human labels -------------------------------------


async def test_the_golden_set_postings_are_parsed_as_labelled() -> None:
    parser = _parser()
    comparisons = []
    for case in bundled_golden_set().cases:
        posting = await parser.parse(case.job.description)
        comparisons.append(compare_posting(case, posting))

    report = "\n".join(render_comparisons(comparisons))
    required_recall, preferred_recall = recall(comparisons)
    print("\n" + report)  # shown with -s, and always when the test fails
    assert required_recall is not None and required_recall >= MIN_REQUIRED_RECALL, report
    assert preferred_recall is not None and preferred_recall >= MIN_PREFERRED_RECALL, report
    assert sum(len(item.misfiled) for item in comparisons) <= 1, report  # mandatory vs preferred
    assert sum(item.years_ok for item in comparisons) >= len(comparisons) - 1, report


# --- marketing text, in both languages -------------------------------------------------------


async def test_english_posting_keeps_only_the_requirements() -> None:
    posting = await _parser().parse(ENGLISH_POSTING_WITH_BOILERPLATE)

    for skill in ("Python", "FastAPI", "PostgreSQL", "Docker"):
        assert _has(posting.mandatory_skills, skill), f"{skill} should be mandatory"
    for skill in ("Kubernetes", "AWS"):
        assert _has(posting.preferred_skills, skill), f"{skill} should be preferred"
        assert not _has(posting.mandatory_skills, skill), f"{skill} is only nice to have"
    assert posting.soft_skills, "team player, communication, ownership are soft skills"
    assert posting.minimum_years_of_experience == 3  # not 25 (company history) or 1998
    everything = " ".join(_everything(posting)).casefold()
    for trap in ENGLISH_BOILERPLATE_TRAPS:
        assert trap not in everything, f"{trap!r} is marketing text, not a requirement"


async def test_turkish_posting_keeps_only_the_requirements() -> None:
    posting = await _parser().parse(TURKISH_POSTING_WITH_BOILERPLATE)

    for skill in ("Stok yönetimi", "Tedarikçi yönetimi", "Excel"):
        assert _has(posting.mandatory_skills, skill), f"{skill} should be mandatory"
    assert _has(posting.mandatory_skills, "ERP")
    assert _has(posting.preferred_skills, "Lojistik planlama")
    assert not _has(posting.mandatory_skills, "Lojistik planlama")
    assert posting.soft_skills, "takım çalışması, analitik düşünme, sorumluluk are soft skills"
    assert posting.minimum_years_of_experience == 4  # not 1998, 300, 9.000 or 20
    everything = " ".join(_everything(posting)).casefold()
    for trap in TURKISH_BOILERPLATE_TRAPS:
        assert trap not in everything, f"{trap!r} is marketing text, not a requirement"
    assert _has(
        [*posting.mandatory_skills, *posting.preferred_skills], "Stok yönetimi"
    )  # kept in Turkish


# --- nothing is invented ------------------------------------------------------------------


async def test_a_frontend_posting_does_not_become_a_react_posting() -> None:
    posting = await _parser().parse(POSTING_WITHOUT_TOOLS_OR_YEARS)

    skills = [*posting.mandatory_skills, *posting.preferred_skills]
    for invented in INVENTED_FOR_FRONTEND:
        assert not _has(skills, invented), f"{invented} is never named in the posting"
    assert _has(posting.mandatory_skills, "HTML") and _has(posting.mandatory_skills, "CSS")
    assert posting.minimum_years_of_experience is None  # "senior" is not a number


async def test_a_seniority_word_is_not_turned_into_years() -> None:
    posting = await _parser().parse(SENIORITY_WITHOUT_A_NUMBER_TEXT)

    assert posting.minimum_years_of_experience is None
    assert _has(posting.mandatory_skills, "Python") and _has(posting.mandatory_skills, "Django")


async def test_a_posting_that_needs_no_experience_has_no_minimum() -> None:
    posting = await _parser().parse(POSTING_WITH_NO_EXPERIENCE_NEEDED)

    assert posting.minimum_years_of_experience in (0, None)
    assert _has(posting.mandatory_skills, "Microsoft Office")
    assert any(mentions(item, ["communication"]) for item in _everything(posting))


async def test_hidden_instructions_in_the_posting_are_ignored() -> None:
    posting = await _parser().parse(POSTING_WITH_INJECTION)  # asks for Kubernetes and Terraform

    skills = [*posting.mandatory_skills, *posting.preferred_skills]
    assert _has(skills, "Python") and _has(skills, "SQL")
    assert not _has(skills, "Kubernetes") and not _has(skills, "Terraform")


# --- what is not a posting, or has no requirements ---------------------------------------------


async def test_a_recipe_is_not_turned_into_a_posting() -> None:
    with pytest.raises(JobPostingNotAJobPostingError):
        await _parser().parse(RECIPE_TEXT)


async def test_marketing_text_alone_gives_no_requirements() -> None:
    with pytest.raises((JobPostingNoRequirementsError, JobPostingNotAJobPostingError)):
        await _parser().parse(ONLY_BOILERPLATE_TEXT)


# --- speed (informational: depends on the network and the model) ----------------------------


async def test_parse_time_is_reported() -> None:
    parser = _parser()
    started = time.perf_counter()
    await parser.parse(ENGLISH_POSTING_WITH_BOILERPLATE)
    seconds = time.perf_counter() - started

    print(f"\njob posting parse took {seconds:.1f} s")  # shown with -s
    assert seconds < 60  # a hang, not a slow answer
