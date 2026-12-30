"""A phrase that names a technology is never met by a general skill ("reporting" is no Power BI)."""

import pytest

from app.schemas.skill import Skill
from app.schemas.skill_normalization import SkillMatch, SkillMatchBatch
from app.services.judge.judge import LLMRequirementJudge
from app.services.skills.dictionary import SkillDictionary
from app.services.skills.normalizer import HybridSkillNormalizer
from tests.fakes import FakeLLMProvider
from tests.judge_fakes import PointingLLM

BOOK = SkillDictionary.bundled()


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ("Power BI ile rapor hazırlama", {"power bi"}),
        ("İleri düzeyde SQL bilgisi", {"sql"}),
        ("Kubernetes'te servis yönetimi", {"kubernetes"}),
        ("rapor hazırlama", set()),
        ("go-to-market stratejisi", set()),
        ("JavaScript", {"javascript"}),
    ],
)
def test_the_technologies_a_phrase_names(text: str, named: set[str]) -> None:
    assert BOOK.technologies_named(text) == named


def skill(name: str) -> Skill:
    return Skill(original=name, canonical=name.lower(), resolution="unchanged")


@pytest.mark.anyio
async def test_the_normalizer_does_not_generalize_a_named_technology() -> None:
    general = next(e.canonical for e in BOOK.general_entries() if e.canonical == "data analysis")
    llm = FakeLLMProvider(
        SkillMatchBatch(
            matches=[SkillMatch(id=0, standard=general), SkillMatch(id=1, standard=general)]
        )
    )
    found = await HybridSkillNormalizer(BOOK, llm).normalize(
        ["Power BI ile veri çözümleme", "Veri çözümleme işleri"]
    )
    assert [item.resolution for item in found] == ["unchanged", "model"]


@pytest.mark.anyio
async def test_the_judge_accepts_only_the_same_technology_for_a_phrase() -> None:
    llm = PointingLLM([(0, 0), (1, 1), (2, 0)])
    wanted = [skill("Power BI ile rapor hazırlama"), skill("Python ile test betiği")]
    met = await LLMRequirementJudge(llm).judge(
        [*wanted, skill("Rapor yazma")], [skill("raporlama"), skill("Python")]
    )
    assert [item.original if item else None for item in met] == [None, "Python", "raporlama"]


@pytest.mark.anyio
async def test_a_wrong_pointer_is_corrected_when_the_cv_has_the_technology() -> None:
    llm = PointingLLM([(0, 0)])  # met, but it points at "raporlama"
    met = await LLMRequirementJudge(llm).judge(
        [skill("Scikit-learn ile tahmin modeli")], [skill("raporlama"), skill("scikit-learn")]
    )
    assert met[0] is not None and met[0].original == "scikit-learn"
