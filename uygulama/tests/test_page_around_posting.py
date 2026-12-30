"""What a job site writes around a posting is not the posting. The case is the Bosch posting on a
job site: "user guides" and "reports", two duties, cost 18 points each (22 December 2026)."""

import pytest

from app.schemas.job_posting import JobPosting
from app.services.job_posting.examples import group_examples
from app.services.job_posting.parser import LLMJobPostingParser
from app.services.job_posting.sections import split_duties, split_sections
from tests.fakes import FakeLLMProvider
from tests.job_samples import posting_answer
from tests.test_requirement_reading_fixes import options

DUTIES = """Your Contribution to Something Big
Support the SAP S/4HANA transformation project through testing, data preparation, and documentation
Contribute to the preparation of user guides, training materials, and process documentation
Support the creation of reports and dashboards using Power BI and other digital tools
"""
ASKED = """What Distinguishes You
3rd or 4th-year undergraduate student in Computer Engineering, or a related field
Strong interest in SAP, digital transformation, data analytics, and AI
Familiarity with Power BI, Tableau, or similar tools
Basic programming knowledge is an asset
Very good command of English
"""
SITE = """Apply now
Check before you apply
Does something look wrong with this listing? Use “Report broken link” in the role details.
Prepare honestly.
Role details
Does the apply link above not work? Report broken link
Skills in this posting
Tableau
Power BI
Free guides for this application
Similar jobs
Product owner
"""
HEAD = "Smart Start Business Analyst\nApply now\nAbout the role\n"


async def _read(text: str, mandatory: list[str], preferred: list[str]) -> JobPosting:
    llm = FakeLLMProvider(posting_answer(title=None, mandatory=mandatory, preferred=preferred))
    return await LLMJobPostingParser(llm, max_retries=0, min_chars=20, max_chars=15_000).parse(text)


@pytest.mark.anyio
@pytest.mark.parametrize("tail", [SITE, SITE.replace("Check before you apply\n", ""), ""])
async def test_the_duties_of_the_bosch_posting_cost_nothing(tail: str) -> None:
    posting = await _read(
        HEAD + DUTIES + ASKED + tail,
        ["user guides", "reports", "data preparation", "Power BI"],
        ["SAP", "digital transformation", "Tableau", "programming knowledge"],
    )
    assert posting.mandatory_skills == ["Power BI"]
    assert not {"user guides", "reports"} & set(posting.preferred_skills)
    assert {"user guides", "reports", "data preparation"} <= set(posting.not_counted)
    assert options(posting) == [["Power BI", "Tableau"]]


def test_the_words_of_a_duty_spread_over_other_lines_do_not_name_it() -> None:
    text = "Responsibilities\nWrite user guides\nRequirements\nCan use SQL\nFollows style guides\n"
    posting, _, dropped = split_duties(JobPosting(mandatory_skills=["user guides", "SQL"]), text)
    assert (posting.mandatory_skills, dropped) == (["SQL"], ["user guides"])


def test_a_duty_that_is_also_asked_stays() -> None:
    text = "Responsibilities\nWrite reports\nRequirements\nExperience writing reports\n"
    posting, _, _ = split_duties(JobPosting(mandatory_skills=["reports"]), text)
    assert posting.mandatory_skills == ["reports"]


def test_a_page_heading_before_the_posting_hides_nothing() -> None:
    text = "Role details\nPython is required\nRequirements\nSQL\nSimilar jobs\nKafka engineer\n"
    sections = split_sections(text)
    assert "Python" in sections.other and sections.requirements.strip() == "SQL"
    assert "Kafka" in sections.page


def test_a_tool_the_model_left_out_of_an_or_similar_list_is_added() -> None:
    posting = group_examples(JobPosting(preferred_skills=["Tableau"]), ASKED)
    assert posting.preferred_skills == ["Tableau", "Power BI"]
    assert options(posting) == [["Power BI", "Tableau"]]


def test_nothing_is_added_to_a_list_the_model_did_not_read() -> None:
    before = JobPosting(mandatory_skills=["SQL"])
    assert group_examples(before, ASKED) == before
