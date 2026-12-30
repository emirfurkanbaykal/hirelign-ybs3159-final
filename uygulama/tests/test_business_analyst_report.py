"""The report of a real business analyst posting (22 December 2026): one department of five read as
a skill, qualities that cost points, one condition counted twice, and tools of the CV not seen."""

import pytest

from app.schemas.job_posting import JobPosting
from app.services.job_posting.departments import join_departments
from app.services.job_posting.examples import group_examples
from app.services.job_posting.parser import LLMJobPostingParser
from app.services.job_posting.requirement_types import split_requirement_types
from app.services.skills.dictionary import SkillDictionary
from app.services.skills.practice import met_in_practice, written_but_not_listed
from tests.fakes import FakeLLMProvider
from tests.job_samples import posting_answer
from tests.test_mine_build import build, cv_of, scored_for
from tests.test_requirement_reading_fixes import cv_with, open_match, options

EDUCATION = (
    "Üniversitelerin Endüstri, Bilgisayar veya Yazılım Mühendisliği, Yönetim Bilişim Sistemleri, "
    "İşletme vb. bölümlerinden mezun,"
)
TEXT = f"""Genel Nitelikler
{EDUCATION}
İş analizi alanında en az 7 yıl deneyim sahibi,
Yazılım ve iş akışı (workflow/BPM) projelerinde uçtan uca aktif rol alan;
Agile/Scrum metodolojileriyle çalışan; Jira üzerinde sprint planlama yürüten,
BPMN ile süreç modellemede yetkin olan;
Temel düzeyde SQL bilgisine sahip olan,
Zamanında proje raporlaması yapma disiplini sergileyen,
Paydaşlarla etkin iletişim kuran, sunum ve ikna becerisi güçlü olan; yazılı iletişimde titiz,
Tercihen farklı sektörlerde iş analizi deneyimi bulunan
İş Tanımı
Projelerin koordine edilmesi
"""
FIELDS = [
    "Endüstri Mühendisliği", "Bilgisayar Mühendisliği", "Yazılım Mühendisliği",
    "Yönetim Bilişim Sistemleri", "İşletme",
]  # fmt: skip
QUALITIES = ["etkin iletişim", "sunum becerisi", "ikna becerisi", "yazılı iletişim"]


@pytest.mark.anyio
async def test_the_reported_reading_is_put_right() -> None:
    read = [
        "Bilgisayar Mühendisliği", "yazılım projeleri", "iş akışı projeleri", "Agile", "Scrum",
        "Jira", "BPMN", "SQL", "proje raporlaması", *QUALITIES,
    ]  # fmt: skip
    llm = FakeLLMProvider(
        posting_answer(
            title=None, mandatory=read, preferred=["farklı sektörlerde iş analizi deneyimi"]
        )
    )
    parser = LLMJobPostingParser(llm, max_retries=0, min_chars=20, max_chars=15_000)
    posting = await parser.parse(TEXT)

    assert posting.field_of_study is not None
    assert posting.field_of_study.fields == FIELDS
    assert posting.field_of_study.related_accepted and posting.field_of_study.required
    assert posting.mandatory_skills == [
        "yazılım projeleri", "iş akışı projeleri", "Agile", "Scrum", "Jira", "BPMN", "SQL",
        "proje raporlaması",
    ]  # fmt: skip
    assert posting.soft_skills == QUALITIES
    assert sorted(options(posting)) == [
        ["Agile", "Scrum"], ["yazılım projeleri", "iş akışı projeleri"],
    ]  # fmt: skip


def test_a_department_by_itself_does_not_become_engineering() -> None:
    line = "Üniversitelerin Matematik, İstatistik veya Bilgisayar Mühendisliği bölümlerinden mezun"
    posting = join_departments(JobPosting(mandatory_skills=["İstatistik", "SQL"]), line)
    assert posting.field_of_study is not None
    assert posting.field_of_study.fields == ["Matematik", "İstatistik", "Bilgisayar Mühendisliği"]
    assert not posting.field_of_study.related_accepted
    assert posting.mandatory_skills == ["SQL"]


@pytest.mark.parametrize(
    "text",
    [
        "Tercihen mezun olmuş, SQL bilen",
        "SQL ve Python bilen, üniversite mezunu",
        "Bilgisayar Mühendisliği bölümü ile ortak çalışacak",
    ],
)
def test_a_line_that_lists_no_departments_changes_nothing(text: str) -> None:
    before = JobPosting(mandatory_skills=["SQL", "Python"])
    assert join_departments(before, text) == before


def test_a_department_asked_as_a_skill_elsewhere_stays_a_skill() -> None:
    text = "Üniversitelerin İstatistik, İşletme bölümlerinden mezun\nİleri istatistik bilgisi"
    posting = join_departments(JobPosting(mandatory_skills=["İstatistik", "İşletme"]), text)
    assert posting.mandatory_skills == ["İstatistik"]


@pytest.mark.parametrize(
    ("item", "quality"),
    [
        ("sunum ve ikna becerisi", True),
        ("written communication", True),
        ("sunum hazırlama", False),
        ("iletişim ağları", False),
        ("yazılı dokümantasyon", False),
    ],
)
def test_what_is_a_quality(item: str, quality: bool) -> None:
    split = split_requirement_types(JobPosting(mandatory_skills=[item, "SQL"]))
    assert (split.soft_skills == [item]) is quality


@pytest.mark.parametrize(
    ("items", "text"),
    [
        (["Python", "Java"], "Python/Java bilen"),  # named technologies are left to the model
        (["süreç analizi", "raporlama"], "süreç analizi ve raporlama yapan"),
        (["yazılım projeleri", "bütçe"], "yazılım ve bütçe projelerinde"),
    ],
)
def test_what_is_not_joined(items: list[str], text: str) -> None:
    assert options(group_examples(JobPosting(mandatory_skills=items), text)) == []


@pytest.mark.parametrize(
    ("wanted", "line", "met"),
    [
        ("BPMN", "Süreçleri BPMN ile modelledim", True),
        ("BPMN", "Süreçleri modelledim", False),
        ("Java", "JavaScript ile form yazdım", False),
        ("Excel", "I excel at teamwork", False),
    ],
)
def test_an_abbreviation_in_the_work_is_evidence(wanted: str, line: str, met: bool) -> None:
    [match] = met_in_practice([open_match(wanted)], cv_with(line), SkillDictionary.bundled())
    assert (match.status == "matched") is met


@pytest.mark.parametrize(
    ("wanted", "line", "written"),
    [
        ("Jira", "Jira üzerinde sprint planladım", True),
        ("Agile", "Çevik ekipte çalıştım", True),
        ("Java", "JavaScript ile form yazdım", False),
        ("Excel", "I excel at teamwork", False),
        ("BPMN", "BPMN ile modelledim", False),  # not in the dictionary: counted as evidence
    ],
)
def test_a_tool_of_the_sentences_is_not_called_unproven(
    wanted: str, line: str, written: bool
) -> None:
    assert written_but_not_listed(wanted, [line], SkillDictionary.bundled()) is written


@pytest.mark.anyio
async def test_the_report_puts_the_required_first_and_names_what_the_cv_writes() -> None:
    job = JobPosting(mandatory_skills=["Jira", "Docker", "Kafka", "Rust"], preferred_skills=["SQL"])
    scored = await scored_for(job, cv_of(skills={"technical_skills": ["Python"]}))
    plain, answer = build(scored), build(scored, written=["Jira ile sprint planladım"])

    assert answer.score == plain.score  # words of the report only
    assert [item.kind for item in answer.requirements] == ["mandatory"] * 4 + ["preferred"]
    by_name = {item.requirement: item for item in answer.requirements}
    assert (by_name["Jira"].status, by_name["Jira"].closest) == ("missing", "Jira")
    assert by_name["Docker"].closest != "Docker"
