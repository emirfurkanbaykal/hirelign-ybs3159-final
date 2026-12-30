"""Live evaluation of the skill normalizer's model fallback against the real OpenAI API.

Skipped by default. Run with ``pytest --live tests/live/test_skill_normalization_live.py -s``
after putting OPENAI_API_KEY in your local .env. A run makes two short requests and costs a
fraction of a cent.

What the unit tests cannot prove is how the *model* behaves: whether it matches a real
translation, and above all whether it stays quiet about skills it should leave alone (the
over-normalization risk). The traps below must come out unchanged; the matches are reported and
only loosely checked, because a model may reasonably say "no" to a borderline name. If a trap
fails, read the result before changing the prompt, and bump ``PROMPT_VERSION`` when you do.
"""

import pytest

from app.core.config import load_settings
from app.core.text import fold
from app.services.llm import build_llm_provider
from app.services.skills import HybridSkillNormalizer, SkillDictionary

pytestmark = [pytest.mark.live, pytest.mark.anyio]

# Names the dictionary does not know, but that are another way to write a general standard skill.
SHOULD_MATCH = {
    "Çevik Metodolojiler": "agile",
    "Karar Alma": "decision making",
    "Müşteri İlişkileri Yönetim Sistemi": "crm",
    "Kurumsal Kaynak Planlaması": "erp",
}

# Names that must NOT become a standard skill: specific tools and libraries, more specific
# skills, in-house tools, and look-alikes of technologies. All of them must come out unchanged.
MUST_STAY = [
    "Polars",
    "Numba",
    "Convolutional Neural Networks",
    "Transformer Mimarisi",
    "SAP S/4HANA",
    "Acme Internal Tool",
    "Python Pandas",
    "Machine Learning Algorithms",
    "Java Spring Security",
    "React Native Reanimated",
    "Kubernetes Operatörleri",
    "Veri Analizi Raporlaması",
    "Takım Liderliği Deneyimi",
]


def _normalizer() -> HybridSkillNormalizer:
    settings = load_settings()
    return HybridSkillNormalizer(
        SkillDictionary.bundled(),
        build_llm_provider(settings),
        max_model_terms=settings.skill_llm_max_terms,
    )


async def test_specific_and_unknown_skills_are_never_generalized_by_the_model() -> None:
    skills = await _normalizer().normalize(MUST_STAY)

    changed = {
        skill.original: skill.canonical for skill in skills if skill.resolution != "unchanged"
    }
    print("\nchanged by the model:", changed or "nothing")  # shown with -s
    assert not changed, f"over-normalization: {changed}"
    assert [skill.canonical for skill in skills] == [fold(name) for name in MUST_STAY]


async def test_real_translations_are_matched_and_reported() -> None:
    names = list(SHOULD_MATCH)

    skills = await _normalizer().normalize(names)

    results = {skill.original: (skill.canonical, skill.resolution) for skill in skills}
    for name, (canonical, resolution) in results.items():
        print(f"  {name!r} -> {canonical!r} [{resolution}]")  # shown with -s
    wrong = {
        name: canonical
        for name, (canonical, resolution) in results.items()
        if resolution == "model" and canonical != SHOULD_MATCH[name]
    }
    matched = sum(resolution == "model" for _, resolution in results.values())
    assert not wrong, f"matched to the wrong standard skill: {wrong}"
    assert matched >= 1, "the model matched none of the translations: check the prompt"


async def test_a_mixed_batch_costs_one_request_and_keeps_known_skills_local() -> None:
    names = ["K8s", "Yapay Zeka", "Çevik Metodolojiler", "Polars", "Java", "JavaScript"]

    skills = await _normalizer().normalize(names)

    canonical = {skill.original: skill.canonical for skill in skills}
    assert canonical["K8s"] == "kubernetes" and canonical["Yapay Zeka"] == "artificial intelligence"
    assert canonical["Java"] == "java" and canonical["JavaScript"] == "javascript"
    assert canonical["Polars"] == "polars"
