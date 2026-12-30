"""A reading that looks wrong is asked for again, and if it stays doubtful it is an error (S8-1)."""

import logging

import pytest

from app.core.job_posting import JobPostingExtractionFailedError, JobPostingNoRequirementsError
from app.schemas.job_posting import JobPosting
from app.services.job_posting import LLMJobPostingParser, ReadingCache, reading_key
from app.services.job_posting.plausibility import (
    FAR_FEWER,
    FAR_FEWER_SHARE,
    LONG_TEXT_CHARS,
    MAX_FOR_LONG_TEXT,
    MAX_SKILL_WORDS,
    MIN_BASELINE,
    SPARSE,
    WORDY,
    reading_problems,
)
from app.services.job_posting.prompts import FEEDBACK_MARKER
from tests.fakes import FakeLLMProvider
from tests.job_samples import posting_answer

pytestmark = pytest.mark.anyio

NAMES = [f"skill{number}" for number in range(40)]


def text_with(names: list[str], *, readable: int = 300) -> str:
    """A posting text that holds every name and has exactly ``readable`` letters (spaces aside)."""
    body = "Requirements: " + ", ".join(names) + ". "
    missing = readable - len("".join(body.split()))
    return body + ("a" * missing if missing > 0 else "")


def reading(count: int) -> JobPosting:
    return JobPosting(mandatory_skills=NAMES[:count])


def codes(text: str, posting: JobPosting, previous: int | None = None) -> list[str]:
    return [code for code, _ in reading_problems(text, posting, previous)]


# === the three signs ==================================================================


def test_a_normal_reading_has_no_doubt() -> None:
    assert reading_problems(text_with(NAMES[:8]), reading(8), None) == []


def test_a_sentence_instead_of_a_skill_is_a_doubt() -> None:
    sentence = " ".join(["zebra"] * (MAX_SKILL_WORDS + 1))
    problems = reading_problems("x", JobPosting(mandatory_skills=[sentence]), None)

    assert [code for code, _ in problems] == [WORDY]
    assert "mandatory_skills[0]" in problems[0][1] and "zebra" not in problems[0][1]


def test_the_words_of_an_item_are_counted_at_the_limit() -> None:
    at_the_limit = " ".join(["zebra"] * MAX_SKILL_WORDS)
    over_the_limit = " ".join(["zebra"] * (MAX_SKILL_WORDS + 1))

    assert codes("x", JobPosting(mandatory_skills=[at_the_limit])) == []
    assert codes("x", JobPosting(soft_skills=[over_the_limit])) == [WORDY]
    assert codes("x", JobPosting(preferred_skills=[over_the_limit])) == [WORDY]


def test_every_long_item_is_named_by_its_place() -> None:
    sentence = " ".join(["zebra"] * (MAX_SKILL_WORDS + 1))
    other = " ".join(["yak"] * (MAX_SKILL_WORDS + 1))
    posting = JobPosting(mandatory_skills=["ok", sentence], preferred_skills=[other])

    instructions = [text for _, text in reading_problems("x", posting, None)]
    assert len(instructions) == 2
    assert "mandatory_skills[1]" in instructions[0] and "preferred_skills[0]" in instructions[1]


@pytest.mark.parametrize(
    ("readable", "found", "doubtful"),
    [
        (LONG_TEXT_CHARS, 1, True),
        (LONG_TEXT_CHARS, MAX_FOR_LONG_TEXT, True),
        (LONG_TEXT_CHARS, MAX_FOR_LONG_TEXT + 1, False),  # three requirements are enough
        (LONG_TEXT_CHARS - 1, 1, False),  # a shorter text may really hold one
        (LONG_TEXT_CHARS * 3, 2, True),
        (LONG_TEXT_CHARS, 0, False),  # nothing at all is another case: "no requirements"
    ],
)
def test_almost_nothing_from_a_long_text(readable: int, found: int, doubtful: bool) -> None:
    text = text_with(NAMES[:found], readable=readable)
    assert len("".join(text.split())) == max(readable, len("".join(text.split())))

    assert (SPARSE in codes(text, reading(found))) is doubtful


def test_the_length_of_the_text_counts_letters_not_spaces() -> None:
    spaced = "word " * 1000  # 5,000 characters, 4,000 of them letters
    short_of_letters = "a " * (LONG_TEXT_CHARS - 1)  # 5,000 characters, 2,499 letters

    assert SPARSE in codes(spaced, reading(1))
    assert SPARSE not in codes(short_of_letters, reading(1))


@pytest.mark.parametrize(
    ("previous", "found", "doubtful"),
    [
        (MIN_BASELINE, 2, True),  # under half of 6
        (MIN_BASELINE, 3, False),  # exactly half is not "far fewer"
        (12, 5, True),
        (12, 6, False),
        (MIN_BASELINE - 1, 0, False),  # a small baseline says little
        (MIN_BASELINE - 1, 1, False),
        (MIN_BASELINE, 0, True),
        (None, 0, False),  # there was no earlier reading
        (20, 20, False),
        (20, 25, False),  # more is not a doubt
    ],
)
def test_far_fewer_than_the_last_reading(previous: int | None, found: int, doubtful: bool) -> None:
    assert (FAR_FEWER in codes("short text", reading(found), previous)) is doubtful


def test_the_instructions_hold_numbers_and_places_never_the_text() -> None:
    text = "SECRET-TEXT " * 400
    posting = JobPosting(mandatory_skills=["SECRET-SKILL"])

    for _, instruction in reading_problems(text, posting, 10):
        assert "SECRET" not in instruction


# === the parser =======================================================================


def parser_with(fake: FakeLLMProvider, cache: ReadingCache | None = None, *, retries: int = 2):  # type: ignore[no-untyped-def]
    return LLMJobPostingParser(
        fake, max_retries=retries, min_chars=20, max_chars=15_000, cache=cache
    )


def answer(count: int) -> dict[str, object]:
    return posting_answer(mandatory=NAMES[:count])


async def test_a_sparse_reading_is_asked_for_again_with_the_reason() -> None:
    text = text_with(NAMES[:10], readable=LONG_TEXT_CHARS)
    fake = FakeLLMProvider(answer(1), answer(10))

    posting = await parser_with(fake).parse(text)

    assert len(posting.mandatory_skills) == 10
    second_message = fake.calls[1][2]
    assert FEEDBACK_MARKER in second_message and "only 1 requirement(s)" in second_message


async def test_a_doubtful_reading_that_stays_doubtful_is_an_error_and_not_a_score() -> None:
    text = text_with(NAMES[:10], readable=LONG_TEXT_CHARS)
    cache = ReadingCache(max_entries=4, ttl_seconds=60)
    fake = FakeLLMProvider(answer(1), answer(2), answer(1))

    with pytest.raises(JobPostingExtractionFailedError):
        await parser_with(fake, cache).parse(text)

    assert len(fake.calls) == 3  # the first try and two more
    assert len(cache) == 0  # the doubtful reading is not kept


async def test_the_doubt_is_logged_by_its_code_alone(caplog: pytest.LogCaptureFixture) -> None:
    text = text_with(NAMES[:10], readable=LONG_TEXT_CHARS)
    fake = FakeLLMProvider(answer(1), answer(10))

    with caplog.at_level(logging.WARNING):
        await parser_with(fake).parse(text)

    log = "\n".join(record.getMessage() for record in caplog.records)
    assert "job_posting_reading_doubtful attempt=1 reasons=sparse" in log
    assert "skill0" not in log


async def test_a_sentence_of_a_skill_is_asked_for_again() -> None:
    sentence = "ownership of the whole delivery chain from the first idea to the live service"
    text = text_with([sentence, *NAMES[:3]])
    fake = FakeLLMProvider(
        posting_answer(mandatory=[sentence, *NAMES[:3]]), posting_answer(mandatory=NAMES[:3])
    )

    posting = await parser_with(fake).parse(text)

    assert posting.mandatory_skills == NAMES[:3]
    assert "mandatory_skills[0] is a sentence" in fake.calls[1][2]


async def test_far_fewer_than_the_last_reading_of_the_same_text_is_asked_for_again() -> None:
    text = text_with(NAMES[:12])
    cache = ReadingCache(max_entries=4, ttl_seconds=60)
    cache.put(reading_key(text), reading(12))
    cache.get(reading_key(text))  # (the reading is still there: give it back)
    # The reading itself is gone (time is up), the number it found stays: simulate that.
    cache._readings.clear()  # noqa: SLF001
    fake = FakeLLMProvider(answer(3), answer(11))

    posting = await parser_with(fake, cache).parse(text)

    assert len(posting.mandatory_skills) == 11
    assert "an earlier reading of the same text found 12" in fake.calls[1][2]


async def test_a_zero_reading_after_a_good_one_is_asked_for_again_not_told_as_no_requirements() -> (
    None
):
    text = text_with(NAMES[:12])
    cache = ReadingCache(max_entries=4, ttl_seconds=60)
    cache.put(reading_key(text), reading(12))
    cache._readings.clear()  # noqa: SLF001
    fake = FakeLLMProvider(posting_answer(), answer(12))

    assert len((await parser_with(fake, cache).parse(text)).mandatory_skills) == 12


async def test_a_text_without_requirements_is_still_told_so() -> None:
    text = text_with([], readable=LONG_TEXT_CHARS)  # a long text of company history
    fake = FakeLLMProvider(posting_answer())

    with pytest.raises(JobPostingNoRequirementsError):
        await parser_with(fake).parse(text)
    assert len(fake.calls) == 1  # not asked again: that would push the model to invent


async def test_a_reading_that_is_fine_is_not_asked_for_twice() -> None:
    text = text_with(NAMES[:10], readable=LONG_TEXT_CHARS)
    fake = FakeLLMProvider(answer(10))

    await parser_with(fake).parse(text)

    assert len(fake.calls) == 1


def test_the_thresholds_are_the_documented_ones() -> None:
    """The README names these numbers: a change of one is a change of the documentation."""
    assert MAX_SKILL_WORDS == 8
    assert LONG_TEXT_CHARS == 2500 and MAX_FOR_LONG_TEXT == 2
    assert MIN_BASELINE == 6
    assert FAR_FEWER_SHARE == 0.5
