"""Tests for the grounding check: nothing the posting text does not support survives.

This is the code-level guarantee behind the "never invent a requirement" rule. It cannot tell
a requirement from a technology named in the company history (the prompt and the live
evaluation cover that), but it does stop invented tools, titles and numbers.
"""

import ast
from pathlib import Path

import pytest

from app.schemas.job_posting import JobPosting
from app.services.job_posting.grounding import (
    TextIndex,
    ground_posting,
    is_stated,
    years_are_stated,
)
from tests.job_samples import (
    ENGLISH_POSTING_WITH_BOILERPLATE,
    INVENTED_FOR_FRONTEND,
    POSTING_WITHOUT_TOOLS_OR_YEARS,
    SENIORITY_WITHOUT_A_NUMBER_TEXT,
    TURKISH_POSTING_WITH_BOILERPLATE,
    english_posting_answer,
    frontend_posting_answer,
    turkish_posting_answer,
)

ROOT = Path(__file__).resolve().parent.parent


def stated(item: str, text: str) -> bool:
    return is_stated(item, TextIndex(text))


# === skills and titles ===============================================================


@pytest.mark.parametrize(
    ("item", "text"),
    [
        ("Python", "Strong Python skills"),
        ("python", "PYTHON required"),
        ("FastAPI", "Experience with FastAPI."),
        ("Power BI", "Power BI ile pano geliştirme"),
        ("CI/CD", "Building CI/CD pipelines"),
        ("C++", "Strong C++ skills"),
        ("C#", "Experience in C# and .NET"),
        (".NET", "Experience in C# and .NET"),
        ("Node.js", "We use Node.js on the server"),
        ("Next.js", "Next.js is a plus"),
        ("Machine Learning", "Machine learning fundamentals"),
        ("Veri görselleştirme", "Veri görselleştirme deneyimi"),
        ("İş Hukuku", "iş hukuku bilgisi"),
        ("İŞ HUKUKU", "Çalışma mevzuatına hâkimiyet: İş Hukuku bilgisi"),
        ("Excel", "Excel'de ileri düzey"),
        ("Python", "Python'da geliştirme"),
        ("SQL", "SQL ile sorgu yazma"),
    ],
)
def test_a_skill_written_in_the_text_is_stated(item: str, text: str) -> None:
    assert stated(item, text)


@pytest.mark.parametrize(
    ("item", "text"),
    [
        ("REST API design", "Experience designing REST APIs."),  # nouns and verbs: short endings
        ("API", "Knowledge of REST APIs"),
        ("PostgreSQL", "Knowledge of Postgres is a plus"),
        ("Postgres", "Knowledge of PostgreSQL is a plus"),
        ("Takım çalışması", "Takım çalışmasına yatkın"),
        ("ERP sistemleri", "ERP sistemlerine hâkim"),
        ("Stok yönetimi", "Stok yönetimini bilen"),
        ("Communication", "Excellent communications"),
        ("Python", "Pythonic thinking"),
    ],
)
def test_a_skill_in_another_form_of_the_same_words_is_stated(item: str, text: str) -> None:
    assert stated(item, text)


@pytest.mark.parametrize(
    ("item", "text"),
    [
        ("React", "We need a Frontend Developer with HTML and CSS."),
        ("SQL", "We need a data analyst."),
        ("Kubernetes", "Experience with Docker"),
        ("Java", "Experience with JavaScript is required."),
        ("JavaScript", "Experience with Java is required."),
        ("SQL", "Experience with SQLite."),
        ("Go", "Good communication and a good attitude"),
        ("Rust", "We are looking for a trustworthy colleague"),
        ("Terraform", ""),
        ("Leadership", "Teamwork is important"),
    ],
)
def test_an_invented_skill_is_not_stated(item: str, text: str) -> None:
    assert not stated(item, text)


def test_single_letter_skills_are_matched_as_whole_words() -> None:
    assert stated("R", "Experience with R and Python")
    assert not stated("R", "Experience with Rust")
    assert not stated("R", "Strong analytical skills")


def test_a_longer_word_is_never_taken_for_a_shorter_one() -> None:
    assert not stated("Java", "JavaScript developer")
    assert not stated("Script", "TypeScript developer")
    assert not stated("Net", "Networking skills")
    assert not stated("Go", "Gopher")


def test_all_words_of_a_skill_must_be_found() -> None:
    assert stated("Deep Learning", "Experience in deep learning is required")
    assert stated("Deep Learning", "Deep reading and learning skills")  # each word occurs
    assert not stated("Deep Learning", "Experience in machine learning")
    assert not stated("Project Management", "Project planning")


def test_a_blank_item_is_never_stated() -> None:
    assert not stated("", "anything")
    assert not stated("   ", "anything")
    assert not stated("***", "anything")
    punctuated = "Skills: Python, SQL. (see below) - and more!"
    assert not stated("", punctuated)  # an empty phrase would "match" between two symbols
    assert not stated("   ", punctuated)
    assert not stated("***", punctuated)


def test_the_job_title_is_checked_like_a_skill() -> None:
    assert stated("Senior Backend Developer", ENGLISH_POSTING_WITH_BOILERPLATE)
    assert stated("Tedarik Zinciri Uzmanı", TURKISH_POSTING_WITH_BOILERPLATE)
    assert not stated("Staff Engineer", ENGLISH_POSTING_WITH_BOILERPLATE)


# === years ===========================================================================


@pytest.mark.parametrize(
    ("years", "text"),
    [
        (3, "at least 3 years"),
        (3, "3+ years of experience"),
        (3, "minimum of 3 years' experience"),
        (3, "Years of experience: 3"),
        (3, "minimum three years"),
        (3, "3 to 5 years"),
        (5, "3 to 5 years"),
        (3, "3-5 years"),
        (5, "3-5 years"),
        (2, "two (2) years"),
        (10, "10+ yrs"),
        (4, "En az 4 yıl tedarik zinciri deneyimi"),
        (4, "4 yıllık deneyim"),
        (4, "4 yıldan fazla"),
        (2, "en az iki yıl"),
        (3, "En Az 3 Yıl"),
        (1, "1 year"),
        (7, "7 sene"),
        (0, "anything at all, there is no number to find"),
    ],
)
def test_years_written_next_to_a_word_for_years_are_stated(years: int, text: str) -> None:
    assert years_are_stated(years, TextIndex(text))


@pytest.mark.parametrize(
    ("years", "text"),
    [
        (5, SENIORITY_WITHOUT_A_NUMBER_TEXT),
        (5, "We need a senior developer"),
        (3, "Founded in 1999 with 3 employees"),
        (3, "3 days at the office, 2 days from home"),
        (25, "Initech has 800 employees and 14 offices"),
        (3, "at least 5 years"),
        (3, "3rd year student"),
        (1, "Bir dakika"),  # "bir" next to a word that is not about years
        (10, "10 kişilik ekip"),
        (3, "a three-person startup"),
        (3, ""),
    ],
)
def test_a_number_that_is_not_about_years_is_not_stated(years: int, text: str) -> None:
    assert not years_are_stated(years, TextIndex(text))


def test_the_year_word_must_be_close_to_the_number() -> None:
    far = "3 candidates will be invited. " + "word " * 10 + "We value years of experience."

    assert not years_are_stated(3, TextIndex(far))


# === ground_posting ==================================================================


def test_a_faithful_answer_loses_nothing() -> None:
    for text, answer in (
        (ENGLISH_POSTING_WITH_BOILERPLATE, english_posting_answer()),
        (TURKISH_POSTING_WITH_BOILERPLATE, turkish_posting_answer()),
        (POSTING_WITHOUT_TOOLS_OR_YEARS, frontend_posting_answer()),
    ):
        posting = JobPosting.model_validate(answer["job_posting"])

        result = ground_posting(posting, text)

        assert result.removed == 0
        assert result.posting == posting


def test_tools_that_only_belong_to_the_field_are_removed() -> None:
    posting = JobPosting.model_validate(
        frontend_posting_answer()["job_posting"]
        | {
            "mandatory_skills": [
                "HTML",
                "CSS",
                *INVENTED_FOR_FRONTEND,
                "Web accessibility",
            ]
        }
    )

    result = ground_posting(posting, POSTING_WITHOUT_TOOLS_OR_YEARS)

    assert result.posting.mandatory_skills == ["HTML", "CSS", "Web accessibility"]
    assert result.removed == len(INVENTED_FOR_FRONTEND)


def test_a_number_of_years_guessed_from_seniority_is_removed() -> None:
    posting = JobPosting(
        job_title="Senior Frontend Developer",
        mandatory_skills=["HTML"],
        minimum_years_of_experience=5,
    )

    result = ground_posting(posting, POSTING_WITHOUT_TOOLS_OR_YEARS)

    assert result.posting.minimum_years_of_experience is None
    assert result.removed == 1
    assert result.posting.job_title == "Senior Frontend Developer"  # stated, so it stays


def test_an_invented_title_is_removed() -> None:
    posting = JobPosting(job_title="Principal Architect", mandatory_skills=["HTML"])

    result = ground_posting(posting, POSTING_WITHOUT_TOOLS_OR_YEARS)

    assert result.posting.job_title is None and result.removed == 1


def test_every_list_is_checked_not_only_the_mandatory_one() -> None:
    posting = JobPosting(
        mandatory_skills=["HTML", "Vue"],
        preferred_skills=["Design systems", "Figma"],
        soft_skills=["Teamwork", "Charisma"],
    )

    result = ground_posting(
        posting, POSTING_WITHOUT_TOOLS_OR_YEARS + "\nYou show teamwork every day."
    )

    assert result.posting.mandatory_skills == ["HTML"]
    assert result.posting.preferred_skills == ["Design systems"]
    assert result.posting.soft_skills == ["Teamwork"]
    assert result.removed == 3


def test_what_remains_keeps_its_order_and_its_original_spelling() -> None:
    posting = JobPosting(mandatory_skills=["css", "Nonsense", "HTML"])

    result = ground_posting(posting, "Skills: HTML and CSS")

    assert result.posting.mandatory_skills == ["css", "HTML"]


def test_the_input_posting_is_not_modified() -> None:
    posting = JobPosting(mandatory_skills=["HTML", "Vue"], minimum_years_of_experience=9)

    ground_posting(posting, POSTING_WITHOUT_TOOLS_OR_YEARS)

    assert posting.mandatory_skills == ["HTML", "Vue"]
    assert posting.minimum_years_of_experience == 9


def test_grounding_twice_changes_nothing_more() -> None:
    posting = JobPosting(mandatory_skills=["HTML", "Vue"], minimum_years_of_experience=9)

    once = ground_posting(posting, POSTING_WITHOUT_TOOLS_OR_YEARS)
    twice = ground_posting(once.posting, POSTING_WITHOUT_TOOLS_OR_YEARS)

    assert twice.removed == 0 and twice.posting == once.posting


def test_a_posting_can_lose_all_requirements() -> None:
    posting = JobPosting(mandatory_skills=["Vue", "React"], minimum_years_of_experience=8)

    result = ground_posting(posting, POSTING_WITHOUT_TOOLS_OR_YEARS)

    assert not result.posting.has_requirements
    assert result.removed == 3


def test_zero_years_means_no_minimum_and_is_kept() -> None:
    posting = JobPosting(mandatory_skills=["Microsoft Office"], minimum_years_of_experience=0)

    result = ground_posting(posting, "No prior experience required. Microsoft Office skills.")

    assert result.posting.minimum_years_of_experience == 0 and result.removed == 0


def test_the_mandatory_wins_rule_still_holds_after_grounding() -> None:
    posting = JobPosting(mandatory_skills=["Python"], preferred_skills=["AWS"])

    result = ground_posting(posting, "Python is required. AWS is a plus.")

    assert result.posting.mandatory_skills == ["Python"]
    assert result.posting.preferred_skills == ["AWS"]


# === documented limits ===============================================================


def test_a_number_from_the_company_history_cannot_be_told_from_a_requirement() -> None:
    """The text says "over 25 years" about the company: grounding sees a number next to
    "years" and cannot know it is not a requirement. The prompt and the live evaluation
    must keep it out; this test documents that this layer does not."""
    posting = JobPosting(mandatory_skills=["Python"], minimum_years_of_experience=25)

    result = ground_posting(posting, ENGLISH_POSTING_WITH_BOILERPLATE)

    assert result.posting.minimum_years_of_experience == 25


def test_a_technology_from_the_marketing_text_is_still_in_the_text() -> None:
    """ "blockchain" is written in the company history; being in the text is all this layer
    checks. Telling it from a requirement is the model's job (and the live evaluation's)."""
    posting = JobPosting(mandatory_skills=["Blockchain"])

    assert ground_posting(posting, ENGLISH_POSTING_WITH_BOILERPLATE).removed == 0


# === architecture: deterministic, no I/O ==============================================

FORBIDDEN_IMPORTS = {
    "openai",
    "tenacity",
    "httpx",
    "httpx2",
    "requests",
    "sqlite3",
    "sqlalchemy",
    "pickle",
    "tempfile",
    "pathlib",
    "random",
    "datetime",
    "time",
}
FORBIDDEN_APP_MODULES = (
    "app.core.llm",
    "app.services.llm",
    "app.services.pdf",
    "app.core.pdf",
    "app.core.job_posting",
)


def test_grounding_is_deterministic_and_does_no_input_or_output() -> None:
    path = ROOT / "app" / "services" / "job_posting" / "grounding.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            imported.add(node.module)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id != "open", "grounding must not open files"

    assert not {name.split(".")[0] for name in imported} & FORBIDDEN_IMPORTS
    assert not [name for name in imported if name.startswith(FORBIDDEN_APP_MODULES)]
