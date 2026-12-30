"""A real posting that could not be read (22 December 2026): long items and swapped headings."""

from typing import Any

import pytest

from app.schemas.job_posting import JobPosting
from app.services.job_posting.parser import LLMJobPostingParser
from app.services.job_posting.swapped_headings import put_headings_right
from tests.fakes import FakeLLMProvider
from tests.job_samples import posting_answer

ANALYSIS = (
    "İş analizi, veri analizi, raporlama veya süreç geliştirme alanlarında deneyim sahibi"
)
DEGREE = (
    "Üniversitelerin İşletme, İktisat, Endüstri Mühendisliği, Yönetim Bilişim Sistemleri, "
    "İstatistik veya ilgili bölümlerinden mezun"
)
TASKS = """Kurum bünyesindeki iş süreçlerini analiz etmek, iyileştirme alanlarını belirlemek,
İnşaat projelerinin bütçe ve hakediş süreçlerini takip ederek raporlamalarını yapmak,
Farklı departmanlardan gelen verileri konsolide ederek yönetim raporları hazırlamak,
Excel ve Power BI gibi araçlar kullanarak dashboard çalışmaları gerçekleştirmek,"""
CONDITIONS = f"""{DEGREE},
{ANALYSIS},
İleri düzey Excel bilgisine sahip,
Power BI veya benzeri veri analiz ve görselleştirme araçlarını kullanabilen,
Analitik düşünme, problem çözme ve yorumlama becerileri gelişmiş,"""
SWAPPED = f"İş Analisti\nGenel Nitelikler\n{TASKS}\nGörev ve Sorumluluklar\n{CONDITIONS}\n"
RIGHT = f"İş Analisti\nGörev ve Sorumluluklar\n{TASKS}\nGenel Nitelikler\n{CONDITIONS}"


@pytest.mark.anyio
async def test_the_posting_that_failed_three_times_is_read_at_once() -> None:
    answer: dict[str, Any] = posting_answer(
        title="İş Analisti",
        mandatory=["Excel", "Power BI", "hakediş", ANALYSIS],
    )
    answer["job_posting"]["other_requirements"] = [DEGREE]
    llm = FakeLLMProvider(answer)
    parser = LLMJobPostingParser(llm, max_retries=0, min_chars=20, max_chars=15_000)

    posting = await parser.parse(SWAPPED)

    parts = ["İş analizi", "veri analizi", "raporlama", "süreç geliştirme"]
    assert posting.mandatory_skills == ["Excel", "Power BI", *parts]  # hakediş is only a duty
    assert [group.options for group in posting.skill_alternatives] == [parts]


def test_headings_over_the_wrong_lists_change_places() -> None:
    assert put_headings_right(SWAPPED) == RIGHT


@pytest.mark.parametrize(
    "text",
    [
        RIGHT,
        "Genel Nitelikler\nPython bilmek\nBilgi sahibi olmak\nMezun olmak\nSorumluluklar\n" + TASKS,
        f"Genel Nitelikler\n{TASKS}\nSorumluluklar\n{TASKS}",
        f"Genel Nitelikler\n{TASKS}",
        "Requirements\nPython\nSQL\nDocker\nResponsibilities\nBuild\nTest\nShip",
    ],
)
def test_other_postings_are_left_as_they_are(text: str) -> None:
    assert put_headings_right(text) == text


def test_a_long_other_requirement_is_cut_at_a_word() -> None:
    [item] = JobPosting(other_requirements=[DEGREE + ", tercihen yüksek lisans"]).other_requirements
    assert len(item) <= 120 and DEGREE.startswith(item)


def test_a_long_list_with_and_is_no_choice() -> None:
    text = "Veri analizi, maliyet kontrolü, bütçe, performans ve kârlılık konularında "
    text += "bilgi sahibi olan"
    posting = JobPosting(mandatory_skills=[text])
    assert posting.mandatory_skills == [
        "Veri analizi", "maliyet kontrolü", "bütçe", "performans", "kârlılık",
    ]  # fmt: skip
    assert posting.skill_alternatives == []
