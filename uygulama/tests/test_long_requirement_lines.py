"""One long line of a posting never costs the whole reading (LinkedIn, business analyst, 502)."""

import logging

import pytest

from app.core.job_posting import JobPostingExtractionFailedError
from app.schemas.job_posting import JobPosting
from app.services.job_posting import LLMJobPostingParser
from app.services.job_posting.optional_items import demote_optional
from app.services.job_posting.sections import split_sections
from tests.fakes import FakeLLMProvider
from tests.job_samples import posting_answer

DESIGN = "Certified in Design Thinking Practices, UX, and CX concepts (preferably)"
SCRUM = "Certified as a Scrum Product Owner and/or a Scrum Master (preferably)"
SDLC = "Understanding of the software development life cycle (SDLC) and SDLC tools such as Jira"
YEARS = (
    "4+ years of experience as a Business Analyst in banking, with hands-on domain knowledge of "
    "corporate and/or commercial lending processes, such as credit underwriting"
)
STUBBORN = "ownership of the whole delivery chain from the first idea to the live service"
SHORT = ["Postman", "SoapUI", "SQL", "PL/SQL", "RESTful API development with JSON"]
POSTING = "Basic Qualifications:\n" + "\n".join(
    [YEARS, "Hands-on experience in Postman or SoapUI", "Hands-on experience in SQL and PL/SQL",
     "Understanding of RESTful API development with JSON", SDLC, DESIGN, SCRUM, STUBBORN]
)  # fmt: skip


def parser(fake: FakeLLMProvider) -> LLMJobPostingParser:
    return LLMJobPostingParser(fake, max_retries=2, min_chars=20, max_chars=15_000)


@pytest.mark.anyio
async def test_the_posting_that_failed_is_read_at_the_first_try() -> None:
    fake = FakeLLMProvider(posting_answer(mandatory=[*SHORT, SDLC, YEARS, DESIGN, SCRUM], years=4))

    posting = await parser(fake).parse(POSTING)

    assert len(fake.calls) == 1
    assert posting.mandatory_skills == [
        *SHORT, "software development life cycle (SDLC)", "SDLC tools such as Jira",
    ]  # fmt: skip
    assert DESIGN in posting.other_requirements and SCRUM in posting.other_requirements
    assert any(item.startswith("4+ years") for item in posting.other_requirements)
    assert posting.minimum_years_of_experience == 4


@pytest.mark.anyio
async def test_a_line_the_model_keeps_copying_is_shown_and_not_scored(
    caplog: pytest.LogCaptureFixture,
) -> None:
    stubborn = posting_answer(mandatory=[*SHORT, STUBBORN])
    fake = FakeLLMProvider(stubborn, stubborn, stubborn)

    with caplog.at_level(logging.INFO):
        posting = await parser(fake).parse(POSTING)

    assert len(fake.calls) == 3  # the model is asked again first
    assert posting.mandatory_skills == SHORT
    assert posting.other_requirements == [STUBBORN]
    log = "\n".join(record.getMessage() for record in caplog.records)
    assert "reasons=wordy long_items=mandatory_skills[5]:14" in log
    assert "job_posting_long_items_moved items=1" in log
    assert "delivery chain" not in log


@pytest.mark.anyio
@pytest.mark.parametrize("mandatory", [[STUBBORN], [STUBBORN, YEARS.split(", ")[1], "SQL"]])
async def test_a_reading_made_mostly_of_sentences_is_still_an_error(mandatory: list[str]) -> None:
    bad = posting_answer(mandatory=mandatory)
    with pytest.raises(JobPostingExtractionFailedError):
        await parser(FakeLLMProvider(bad, bad, bad)).parse(POSTING)


def test_short_items_are_left_as_they_are() -> None:
    items = ["Certified Scrum Master", "Hands-on experience in SQL and PL/SQL"]
    posting = JobPosting(mandatory_skills=items)
    assert posting.mandatory_skills == items and posting.other_requirements == []


def test_a_full_list_of_other_requirements_does_not_refuse_the_reading() -> None:
    full = [f"other {number}" for number in range(20)]
    posting = JobPosting(mandatory_skills=["SQL", DESIGN], other_requirements=full)
    assert posting.other_requirements == full and DESIGN in posting.mandatory_skills


@pytest.mark.parametrize("mark", ["(preferably)", "(preferred)"])
def test_a_line_marked_as_preferred_in_brackets_is_a_plus(mark: str) -> None:
    text = f"Requirements\nSQL\nExperience with Docker {mark}"
    posting = demote_optional(JobPosting(mandatory_skills=["SQL", "Docker"]), text)
    assert (posting.mandatory_skills, posting.preferred_skills) == (["SQL"], ["Docker"])


@pytest.mark.parametrize("kind", ["Basic", "Minimum", "Required", "Preferred", "Key", "Desired"])
def test_a_qualified_qualifications_heading_is_a_heading(kind: str) -> None:
    sections = split_sections(f"{kind} Qualifications:\nSQL\nResponsibilities:\nReports")
    assert (sections.requirements, sections.duties) == ("SQL", "Reports")


def test_a_sentence_about_qualifications_is_not_a_heading() -> None:
    assert not split_sections("Basic qualifications include Python and SQL").has_requirements
