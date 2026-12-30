"""Pages write the heading of the requirements with a curly apostrophe: it is the same one.

When it was missed, all that the posting asks was read as a duty: the language and the degree were
not counted. Fictional posting; no model.
"""

import pytest

from app.schemas.job_posting import JobPosting
from app.services.job_posting.sections import drop_out_of_context, split_duties, split_sections

POSTING = """Örnek Liman operates fictional ports.
Responsibilities:
Use data modeling to present datasets
What We{mark}re Looking For:
Bachelor{mark}s degree in Industrial Engineering
Fluency in written and spoken English is required
Advanced knowledge of SQL
"""


@pytest.mark.parametrize("mark", ["'", "\u2019", "\u2018", "\u02bc"])
def test_the_requirements_are_found_whatever_the_apostrophe(mark: str) -> None:
    text = POSTING.format(mark=mark)
    assert "English" in split_sections(text).requirements
    read = JobPosting.model_validate(
        {
            "job_title": "Data Analyst",
            "mandatory_skills": ["SQL", "data modeling"],
            "language_requirements": [{"name": "English", "level": None, "required": True}],
            "field_of_study": {
                "fields": ["Industrial Engineering"],
                "related_accepted": False,
                "required": True,
            },
        }
    )
    posting, _, duties = split_duties(read, text)
    posting, dropped = drop_out_of_context(posting, text)
    assert posting.mandatory_skills == ["SQL"]
    assert duties == ["data modeling"]
    assert [item.name for item in posting.language_requirements] == ["English"]
    assert posting.field_of_study is not None
    assert dropped == []


@pytest.mark.parametrize(
    "heading",
    ["Who You Are:", "Your profile", "Who we\u2019re looking for", "What You\u2019ll Bring"],
)
def test_other_english_headings_of_the_requirements(heading: str) -> None:
    text = f"Responsibilities:\nWrite reports\n{heading}\nSQL\n"
    assert split_sections(text).requirements.strip() == "SQL"


def test_who_we_are_is_still_the_company() -> None:
    assert "ports" in split_sections("Who we are\nWe run ports\n").company
