"""Review issue: a skill named only under "Yapacakların" (duties) lowered the score.

Postings list what the person will do apart from what the person must bring. A tool named only in
the duties is something the job involves, not a requirement.
"""

import pytest

from app.schemas.job_posting import JobPosting
from app.services.job_posting.sections import separate_duties, split_sections
from tests.job_samples import posting_answer
from tests.test_job_posting_parser import parse

TURKISH = """Backend Geliştirici

Yapacakların:
- Kafka ile olay tabanlı servisler geliştirmek
- Grafana panolarını takip etmek

Senden beklediklerimiz:
- Python
- PostgreSQL
"""

ENGLISH_NO_REQUIREMENTS = """Data Analyst

What you'll do
- Build dashboards in Tableau
- Clean data with Python
"""


def test_the_text_is_cut_at_its_headings_in_turkish_and_english() -> None:
    sections = split_sections(TURKISH)

    assert "Kafka" in sections.duties and "Grafana" in sections.duties
    assert "Python" in sections.requirements and "Kafka" not in sections.requirements
    assert "Backend Geliştirici" in sections.other


@pytest.mark.parametrize(
    "line",
    [
        "Sorumluluklar",
        "## Görev ve Sorumluluklar",
        "Neler yapacaksın?",
        "Key Responsibilities",
        "**What you'll do:**",
        "- Yapacakların: Kafka ile servis yazmak",
    ],
)
def test_duty_headings_are_recognized(line: str) -> None:
    assert split_sections(f"{line}\nKafka\n").has_duties


@pytest.mark.parametrize(
    "line",
    ["The role requires Python and SQL", "Responsibilities include owning the API layer"],
)
def test_a_sentence_that_starts_like_a_heading_is_not_one(line: str) -> None:
    assert not split_sections(f"{line}\nKafka\n").has_duties


def test_a_skill_only_in_the_duties_is_not_a_requirement() -> None:
    posting = JobPosting(
        mandatory_skills=["Kafka", "Python", "PostgreSQL"], preferred_skills=["Grafana"]
    )

    separated, moved = separate_duties(posting, TURKISH)

    assert separated.mandatory_skills == ["Python", "PostgreSQL"]
    assert separated.preferred_skills == [] and moved == 2


def test_a_skill_named_in_both_the_duties_and_the_requirements_stays() -> None:
    text = TURKISH.replace("- PostgreSQL", "- PostgreSQL\n- Kafka")
    posting = JobPosting(mandatory_skills=["Kafka", "Python", "PostgreSQL"])

    separated, moved = separate_duties(posting, text)

    assert separated.mandatory_skills == ["Kafka", "Python", "PostgreSQL"] and moved == 0


def test_without_a_requirements_section_the_duties_are_only_a_plus() -> None:
    posting = JobPosting(mandatory_skills=["Tableau", "Python"])

    separated, moved = separate_duties(posting, ENGLISH_NO_REQUIREMENTS)

    assert separated.mandatory_skills == [] and moved == 2
    assert separated.preferred_skills == ["Tableau", "Python"]


def test_a_posting_without_a_duties_section_is_left_alone() -> None:
    posting = JobPosting(mandatory_skills=["Python"])

    assert separate_duties(posting, "Requirements:\n- Python\n") == (posting, 0)


def test_an_option_group_loses_an_option_that_only_the_duties_named() -> None:
    from app.schemas.job_posting import SkillAlternatives

    posting = JobPosting(
        mandatory_skills=["Kafka", "Python", "PostgreSQL"],
        skill_alternatives=[SkillAlternatives(options=["Kafka", "Python"], open_ended=False)],
    )

    separated, _ = separate_duties(posting, TURKISH)

    assert separated.skill_alternatives == []  # one option left of a closed choice: no choice


@pytest.mark.anyio
async def test_the_parser_drops_what_only_the_duties_name() -> None:
    answer = posting_answer(
        title="Backend Geliştirici",
        mandatory=["Kafka", "Python", "PostgreSQL"],
        preferred=["Grafana"],
    )

    posting = await parse(TURKISH, answer)

    assert posting.mandatory_skills == ["Python", "PostgreSQL"]
    assert posting.preferred_skills == []
