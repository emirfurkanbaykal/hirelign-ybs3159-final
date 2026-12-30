"""The memory of posting readings (S8-1): one text is read once, nothing of a CV is kept."""

import logging

import pytest

from app.core.job_posting import JobPostingExtractionFailedError, JobPostingNoRequirementsError
from app.schemas.job_posting import JobPosting
from app.services.job_posting import LLMJobPostingParser, ReadingCache, reading_key
from app.services.job_posting.cache import COUNTS_PER_ENTRY, requirement_count
from app.services.job_posting.prompts import PROMPT_VERSION
from tests.fakes import FakeLLMProvider
from tests.job_samples import posting_answer

pytestmark = pytest.mark.anyio

TEXT = (
    "Requirements: Python, FastAPI, PostgreSQL and Docker. Nice to have: Kubernetes. "
    "You work well in a team. At least three years of experience in backend work."
)
SECRET = "SECRET-POSTING-WORD-5521"


class Clock:
    """A clock the test moves by hand."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def posting(mandatory: list[str], preferred: list[str] | None = None) -> JobPosting:
    return JobPosting(mandatory_skills=mandatory, preferred_skills=preferred or [])


def answer(*mandatory: str) -> dict[str, object]:
    return posting_answer(mandatory=list(mandatory))


def parser_with(
    fake: FakeLLMProvider, cache: ReadingCache | None, *, retries: int = 2
) -> LLMJobPostingParser:
    return LLMJobPostingParser(
        fake, max_retries=retries, min_chars=20, max_chars=15_000, cache=cache
    )


# === the key ==========================================================================


def test_the_same_lines_make_the_same_key_whatever_the_spacing() -> None:
    assert reading_key("Python  and\t SQL\t") == reading_key(" Python and SQL")
    assert reading_key("Python\n\n \n SQL\r\n") == reading_key("Python\nSQL")
    # A text on one line lost its headings: it never shares the reading of the text with lines.
    assert reading_key("Python\nSQL") != reading_key("Python SQL")
    assert reading_key("Python and SQL") != reading_key("Python and sql")  # a different text
    assert reading_key("Python and SQL") != reading_key("Python and SQL.")


def test_the_key_depends_on_the_prompt_version(monkeypatch: pytest.MonkeyPatch) -> None:
    before = reading_key("Python")
    monkeypatch.setattr("app.services.job_posting.cache.PROMPT_VERSION", PROMPT_VERSION + "x")
    assert reading_key("Python") != before  # a new prompt reads again: old readings do not apply


def test_the_key_is_a_hash_and_never_holds_the_text() -> None:
    key = reading_key(SECRET + " Python")
    assert len(key) == 64 and set(key) <= set("0123456789abcdef")
    assert SECRET not in key


# === the cache itself =================================================================


def test_a_reading_comes_back_as_a_copy() -> None:
    cache = ReadingCache(max_entries=4, ttl_seconds=60)
    cache.put("k", posting(["Python", "SQL"]))

    first = cache.get("k")
    assert first is not None
    first.mandatory_skills.append("Changed")  # what a caller does with its copy stays with it
    second = cache.get("k")

    assert second is not None and second.mandatory_skills == ["Python", "SQL"]
    assert cache.get("other") is None


def test_the_reading_that_was_put_is_a_copy_too() -> None:
    cache = ReadingCache(max_entries=4, ttl_seconds=60)
    original = posting(["Python"])
    cache.put("k", original)
    original.mandatory_skills.append("Changed")

    kept = cache.get("k")
    assert kept is not None and kept.mandatory_skills == ["Python"]


def test_a_reading_is_forgotten_after_its_time_but_not_before() -> None:
    clock = Clock()
    cache = ReadingCache(max_entries=4, ttl_seconds=60, clock=clock)
    cache.put("k", posting(["Python"]))

    clock.now += 59.9
    assert cache.get("k") is not None
    clock.now += 0.1  # 60 seconds after it was made: the time is up
    assert cache.get("k") is None
    assert len(cache) == 0


def test_using_a_reading_does_not_make_it_live_longer() -> None:
    clock = Clock()
    cache = ReadingCache(max_entries=4, ttl_seconds=60, clock=clock)
    cache.put("k", posting(["Python"]))
    clock.now += 40
    assert cache.get("k") is not None
    clock.now += 25  # 65 seconds after it was made, 25 after it was last used

    assert cache.get("k") is None


def test_the_oldest_unused_reading_goes_first_when_the_cache_is_full() -> None:
    cache = ReadingCache(max_entries=2, ttl_seconds=60)
    cache.put("a", posting(["A"]))
    cache.put("b", posting(["B"]))
    assert cache.get("a") is not None  # a is used: b is now the oldest unused one
    cache.put("c", posting(["C"]))

    assert cache.get("b") is None
    assert cache.get("a") is not None and cache.get("c") is not None
    assert len(cache) == 2


def test_putting_the_same_key_again_replaces_it_and_restarts_its_time() -> None:
    clock = Clock()
    cache = ReadingCache(max_entries=2, ttl_seconds=60, clock=clock)
    cache.put("k", posting(["Old"]))
    clock.now += 50
    cache.put("k", posting(["New", "Newer"]))
    clock.now += 50

    kept = cache.get("k")
    assert kept is not None and kept.mandatory_skills == ["New", "Newer"]
    assert len(cache) == 1


def test_the_count_of_the_last_reading_outlives_the_reading() -> None:
    clock = Clock()
    cache = ReadingCache(max_entries=2, ttl_seconds=60, clock=clock)
    assert cache.last_count("k") is None
    cache.put("k", posting(["A", "B", "C"], ["D"]))
    clock.now += 1000

    assert cache.get("k") is None  # the reading is gone ...
    assert cache.last_count("k") == 4  # ... the number of requirements it found is not


def test_the_counts_are_bounded_too() -> None:
    cache = ReadingCache(max_entries=2, ttl_seconds=60)
    for number in range(2 * COUNTS_PER_ENTRY + 1):
        cache.put(f"k{number}", posting(["A"]))

    assert cache.last_count("k0") is None  # the oldest was dropped
    assert cache.last_count("k1") == 1
    assert cache.last_count(f"k{2 * COUNTS_PER_ENTRY}") == 1


def test_requirements_are_counted_over_the_three_lists() -> None:
    reading = JobPosting(
        mandatory_skills=["A", "B"], preferred_skills=["C"], soft_skills=["D", "E", "F"]
    )
    assert requirement_count(reading) == 6
    assert requirement_count(JobPosting(minimum_years_of_experience=3)) == 0  # years are not skills


def test_clear_forgets_everything() -> None:
    cache = ReadingCache(max_entries=2, ttl_seconds=60)
    cache.put("k", posting(["A"]))
    cache.clear()

    assert cache.get("k") is None and cache.last_count("k") is None and len(cache) == 0


@pytest.mark.parametrize(("entries", "ttl"), [(0, 60.0), (-1, 60.0), (1, 0.0), (1, -5.0)])
def test_a_cache_without_room_or_time_is_refused(entries: int, ttl: float) -> None:
    with pytest.raises(ValueError):
        ReadingCache(max_entries=entries, ttl_seconds=ttl)


# === the parser with it ================================================================


async def test_the_same_text_is_read_once() -> None:
    fake = FakeLLMProvider(answer("Python", "FastAPI"))  # one answer: a second call would fail
    parser = parser_with(fake, ReadingCache(max_entries=4, ttl_seconds=60))

    first = await parser.parse(TEXT)
    second = await parser.parse(TEXT)

    assert len(fake.calls) == 1
    assert second == first


async def test_two_readings_that_the_model_would_make_differently_become_one() -> None:
    """The failure of the manual runs: 12 requirements the first time, 13 the second."""
    fake = FakeLLMProvider(answer("Python", "FastAPI"), answer("Python", "FastAPI", "Docker"))
    parser = parser_with(fake, ReadingCache(max_entries=4, ttl_seconds=60))

    first = await parser.parse(TEXT)
    second = await parser.parse(TEXT)

    assert first.mandatory_skills == second.mandatory_skills == ["Python", "FastAPI"]


async def test_the_spacing_of_the_text_does_not_matter() -> None:
    fake = FakeLLMProvider(answer("Python", "FastAPI"))
    parser = parser_with(fake, ReadingCache(max_entries=4, ttl_seconds=60))

    await parser.parse(TEXT)
    await parser.parse("  " + TEXT.replace(" ", "  ") + "\n\n")

    assert len(fake.calls) == 1


async def test_another_text_is_read_again() -> None:
    fake = FakeLLMProvider(answer("Python", "FastAPI"), answer("Python", "Docker"))
    parser = parser_with(fake, ReadingCache(max_entries=4, ttl_seconds=60))

    first = await parser.parse(TEXT)
    second = await parser.parse(TEXT + " Docker is used a lot.")

    assert len(fake.calls) == 2
    assert first.mandatory_skills != second.mandatory_skills


async def test_without_a_cache_every_text_is_read_again() -> None:
    fake = FakeLLMProvider(answer("Python", "FastAPI"), answer("Python", "FastAPI", "Docker"))
    parser = parser_with(fake, None)

    first = await parser.parse(TEXT)
    second = await parser.parse(TEXT)

    assert len(fake.calls) == 2
    assert first.mandatory_skills != second.mandatory_skills


async def test_after_its_time_a_text_is_read_again() -> None:
    clock = Clock()
    fake = FakeLLMProvider(answer("Python", "FastAPI"), answer("Python", "FastAPI", "Docker"))
    parser = parser_with(fake, ReadingCache(max_entries=4, ttl_seconds=60, clock=clock))

    await parser.parse(TEXT)
    clock.now += 61
    second = await parser.parse(TEXT)

    assert len(fake.calls) == 2
    assert second.mandatory_skills == ["Python", "FastAPI", "Docker"]


async def test_what_the_caller_does_with_the_reading_does_not_reach_the_next_one() -> None:
    fake = FakeLLMProvider(answer("Python", "FastAPI"))
    parser = parser_with(fake, ReadingCache(max_entries=4, ttl_seconds=60))

    first = await parser.parse(TEXT)
    first.mandatory_skills.append("Changed")
    second = await parser.parse(TEXT)

    assert second.mandatory_skills == ["Python", "FastAPI"]


async def test_a_text_that_is_not_a_posting_or_has_no_requirement_is_not_kept() -> None:
    cache = ReadingCache(max_entries=4, ttl_seconds=60)
    fake = FakeLLMProvider(posting_answer(), answer("Python"))
    parser = parser_with(fake, cache)
    text = "Founded long ago, we love tea and we have a very nice office with a view."

    with pytest.raises(JobPostingNoRequirementsError):
        await parser.parse(text)
    assert len(cache) == 0 and cache.last_count(reading_key(text)) is None


async def test_a_failed_reading_is_not_kept() -> None:
    cache = ReadingCache(max_entries=4, ttl_seconds=60)
    bad = posting_answer(mandatory=["x" * 100])
    fake = FakeLLMProvider(bad, bad, bad, answer("Python", "FastAPI"))
    parser = parser_with(fake, cache)

    with pytest.raises(JobPostingExtractionFailedError):
        await parser.parse(TEXT)
    assert len(cache) == 0

    assert (await parser.parse(TEXT)).mandatory_skills == ["Python", "FastAPI"]  # then it works
    assert len(cache) == 1


async def test_what_is_kept_holds_no_text_and_the_log_holds_no_skill(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cache = ReadingCache(max_entries=4, ttl_seconds=60)
    text = f"{SECRET} Requirements: Python, FastAPI and Docker. {SECRET}"
    fake = FakeLLMProvider(answer("Python", "FastAPI", "Docker"))
    parser = parser_with(fake, cache)

    with caplog.at_level(logging.INFO):
        await parser.parse(text)
        await parser.parse(text)

    log = "\n".join(record.getMessage() for record in caplog.records)
    assert (
        "job_posting_parsed" in log and "job_posting_reused mandatory=3 preferred=0 soft=0" in log
    )
    for secret in (SECRET, "Python", "FastAPI", "Docker"):
        assert secret not in log
    assert SECRET not in repr(vars(cache))  # the text is not in the cache either
