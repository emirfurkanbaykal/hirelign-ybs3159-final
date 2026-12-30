"""The quick label counts a job title the same in Turkish and English (no model, no network)."""

import pytest

from app.core.jobs import JobHit
from app.schemas.cv import CV
from app.services.jobs.precheck import cv_terms, precheck
from tests.match_helpers import cv_json

TEXT = "The team is friendly and the office is close to the metro station in the centre."


def _rank(cv_title: str, posting_title: str) -> float:
    """The title's share alone: a CV without skills, a posting with a text."""
    cv = CV.model_validate(cv_json())
    skills = cv.skills.model_copy(update={"technical_skills": []})
    cv = cv.model_copy(update={"skills": skills, "work_experience": []})
    hit = JobHit(title=posting_title, url="https://firma.example.com/jobs/1", snippet=TEXT)
    return precheck(cv_terms(cv, cv_title), hit).rank


@pytest.mark.parametrize(
    ("turkish", "english"),
    [
        ("İş Analisti", "Business Analyst"),
        ("Veri Analisti", "Data Analyst"),
        ("Sistem Analisti", "Systems Analyst"),
        ("Finansal Analist", "Financial Analyst"),
        ("Yazılım Geliştirici", "Software Developer"),
        ("Yazılım Mühendisi", "Software Engineer"),
        ("Yazılım Geliştiricisi", "Software Engineer"),
        ("İş Zekası Uzmanı", "Business Intelligence Specialist"),
        ("İş Zekâsı Analisti", "BI Analyst"),
        ("Proje Yöneticisi", "Project Manager"),
        ("Ürün Yöneticisi", "Product Manager"),
        ("İK Uzmanı", "HR Specialist"),
        ("İnsan Kaynakları Uzmanı", "Human Resources Specialist"),
        ("Muhasebeci", "Accountant"),
        ("Muhasebe Uzmanı", "Accounting Specialist"),
        ("Pazarlama Uzmanı", "Marketing Specialist"),
        ("Pazarlama Müdürü", "Marketing Manager"),
        ("Satış Temsilcisi", "Sales Representative"),
        ("Satış Müdürü", "Sales Manager"),
        ("Tedarik Zinciri Uzmanı", "Supply Chain Specialist"),
    ],
)
def test_a_title_is_the_same_in_both_languages(turkish: str, english: str) -> None:
    assert _rank(turkish, english) == 1.0
    assert _rank(english, turkish) == 1.0


@pytest.mark.parametrize(
    "written",
    [
        "İŞ ANALİSTİ",
        "IŞ ANALISTI",
        "iş analisti",
        "İş Analistleri",
        "İş Analisti'ne",
        "Is Analisti",
    ],
)
def test_case_dotted_i_and_endings_do_not_matter(written: str) -> None:
    assert _rank("Business Analyst", written) == 1.0
    assert _rank(written, "Business Analyst") == 1.0


def test_the_title_may_stand_among_other_words() -> None:
    assert _rank("İş Analisti", "Senior Business Analyst (Remote) - Istanbul") == 1.0
    assert _rank("Business Analyst", "Bankacılık / Kıdemli İş Analisti") == 1.0


@pytest.mark.parametrize(
    ("cv_title", "posting_title"),
    [
        ("İş Analisti", "Data Analyst"),
        ("Veri Analisti", "Business Analyst"),
        ("İş Analisti", "Business Intelligence Analyst"),
        ("Satış Analisti", "Business Analyst"),
        ("Proje Yöneticisi", "Product Manager"),
        ("Sistem Yöneticisi", "Product Manager"),
        ("Yazılım Mühendisliği", "Software Engineer"),  # a department, not a job
        ("Kıdemli İş Analisti", "Senior Data Analyst"),  # the level alone earns nothing
    ],
)
def test_different_jobs_get_nothing_from_the_mapping(cv_title: str, posting_title: str) -> None:
    assert _rank(cv_title, posting_title) == 0


def test_levels_match_their_own_translation_only() -> None:
    assert _rank("Kıdemli Veri Analisti", "Senior Data Analyst") == 1.0
    assert _rank("Data Analyst Intern", "Stajyer Veri Analisti") == 1.0
    assert _rank("Kıdemli Veri Analisti", "Junior Data Analyst") == pytest.approx(2 / 3)
    assert _rank("Junior Data Analyst", "Kıdemli Veri Analisti") == pytest.approx(2 / 3)


def test_an_assistant_is_not_the_manager() -> None:
    assert _rank("Satış Müdürü", "Satış Müdür Yardımcısı") == 0.5  # as the words alone give
    assert _rank("Satış Müdürü", "Assistant Sales Manager") == 0


def test_what_the_words_alone_give_is_never_lowered() -> None:
    assert _rank("İş Analisti", "Veri Analisti") == 1.0  # "iş" is too short to count: as before
    assert _rank("Backend Developer", "Backend Developer") == 1.0
    assert _rank("Data Analyst", "Business Analyst") == 0.5


def test_two_short_titles_with_the_same_long_word_both_count() -> None:
    """ "İK" and "BT" are too short to be words: both titles are "uzmanı" to the plain check."""
    cv = CV.model_validate(cv_json())
    first = cv.work_experience[0]
    jobs = [
        first.model_copy(update={"job_title": title})
        for title in ("BT Uzmanı", "İK Uzmanı", "Garson", "Kasiyer")
    ]
    terms = cv_terms(cv.model_copy(update={"work_experience": jobs}))

    assert [set(words) for words in terms.titles] == [{"uzmani"}, {"garson"}, {"kasiyer"}]
    hit = JobHit(title="HR Specialist", url="https://firma.example.com/jobs/1", snippet=None)
    assert precheck(terms, hit).level == "medium"


def test_the_label_of_a_translated_posting_rises() -> None:
    cv = CV.model_validate(cv_json())
    skill = cv.skills.technical_skills[0]
    hit = JobHit(
        title="Business Analyst",
        url="https://firma.example.com/jobs/1",
        snippet=f"{TEXT} You know {skill}.",
    )
    assert precheck(cv_terms(cv, "Garson"), hit).level == "low"
    assert precheck(cv_terms(cv, "İş Analisti"), hit).level == "medium"
