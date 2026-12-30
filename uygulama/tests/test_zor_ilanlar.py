"""F3 (kırmızı iskelet): zor ilan seti (S1), sahte model kayıtlı cevabıyla (F3-AC-56, F3-AC-66).

Her ilanın sahte cevabı gerçek modelin elle testte yaptığı türden hatayı bilerek içerir
(tanıtımdaki alan adını bölüm sanmak, görevdeki aracı zorunlu saymak, tanıtımdaki yılı deneyim
sanmak). Okuyucunun kuralları (grounding, bağlam denetimi, görev ayrımı) bu hataları temizlemeli.
Gerçek modele istek yok (E75); gerçek modele bağlı beklentiler JSON'daki
``gercek_model_beklentisi`` alanında, kullanıcının elle denemesi için durur.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from app.core.text import fold
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.services.job_posting import LLMJobPostingParser
from tests.fakes import FakeLLMProvider

pytestmark = pytest.mark.anyio

SET = Path(__file__).resolve().parent / "fixtures" / "zor-ilanlar"


def _cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for path in sorted(SET.glob("*.json")):
        case: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        case["text"] = (SET / case["metin"]).read_text(encoding="utf-8")
        cases.append(case)
    return cases


CASES = _cases()
IDS = [case["kimlik"] for case in CASES]


async def _parse(case: dict[str, Any]) -> JobPosting:
    parser = LLMJobPostingParser(
        FakeLLMProvider(case["sahte_model_cevabi"]), max_retries=0, min_chars=20, max_chars=15_000
    )
    return await parser.parse(case["text"])


def _all_names(posting: JobPosting) -> set[str]:
    names = [
        *posting.mandatory_skills,
        *posting.preferred_skills,
        *posting.soft_skills,
        *posting.other_requirements,
        *(language.name for language in posting.language_requirements),
    ]
    if posting.field_of_study is not None:
        names += posting.field_of_study.fields
    return {fold(name) for name in names}


def _folded(items: list[str]) -> set[str]:
    return {fold(item) for item in items}


# --- set kendisi (koruma: dosyalar var olduğu sürece yeşil) ------------------------------


def test_set_has_the_five_starting_patterns_and_the_et3_posting() -> None:
    assert len(CASES) >= 6
    for case in CASES:
        assert "Örnek" in case["text"] and "A.Ş." in case["text"], case["kimlik"]
        assert case["olmamasi_gerekenler"], case["kimlik"]
        assert case["gercek_model_beklentisi"], case["kimlik"]


# --- AC-56: beklenenler korunur (koruma: bugün de yeşil olmalı) --------------------------


@pytest.mark.parametrize("case", CASES, ids=IDS)
async def test_expected_requirements_survive_the_rules(case: dict[str, Any]) -> None:
    posting = await _parse(case)
    expected = case["beklenen"]

    assert _folded(expected["mandatory_skills"]) <= _folded(posting.mandatory_skills)
    assert _folded(expected["preferred_skills"]) <= _folded(posting.preferred_skills)
    assert _folded(expected["soft_skills"]) <= _folded(posting.soft_skills)
    assert _folded(expected["other_requirements"]) <= _folded(posting.other_requirements)
    assert _folded(expected["languages"]) <= _folded(
        [language.name for language in posting.language_requirements]
    )
    if expected["field_of_study"] is not None:
        assert posting.field_of_study is not None
        assert _folded(expected["field_of_study"]) <= _folded(posting.field_of_study.fields)
    if expected["minimum_years_of_experience"] is not None:
        assert posting.minimum_years_of_experience == expected["minimum_years_of_experience"]


# --- AC-56: olmaması gerekenler yok (KIRMIZI: bağlam denetimi yok) -----------------------


@pytest.mark.parametrize("case", CASES, ids=IDS)
async def test_nothing_from_the_company_text_or_duties_is_a_requirement(
    case: dict[str, Any],
) -> None:
    posting = await _parse(case)
    expected = case["beklenen"]

    leaked = _all_names(posting) & _folded(case["olmamasi_gerekenler"])
    assert not leaked, leaked
    if expected["field_of_study"] is None:
        assert posting.field_of_study is None
    else:
        assert posting.field_of_study is not None
        assert _folded(posting.field_of_study.fields) == _folded(expected["field_of_study"])
    assert posting.minimum_years_of_experience == expected["minimum_years_of_experience"]


@pytest.mark.parametrize("case", CASES, ids=IDS)
async def test_what_was_not_counted_is_kept_for_the_candidate(case: dict[str, Any]) -> None:
    """S3: düşürülen ama metinde geçen öğeler sessizce kaybolmaz (``not_counted``)."""
    posting = await _parse(case)

    assert _folded(list(posting.not_counted)) == _folded(case["kosul_sayilmayanlar"])


# --- AC-66: ilanda yalnız diğer koşullar varsa skor yoktur (KIRMIZI) ---------------------


async def test_a_posting_with_only_other_requirements_has_nothing_to_score() -> None:
    from app.core.scoring import NoScorableRequirementsError
    from app.services.scoring import ScoringService
    from tests.test_mine_build import AS_OF, prepare
    from tests.test_scoring_service import toy_matcher

    case = next(case for case in CASES if case["kimlik"].startswith("03"))
    posting = await _parse(case)
    cv = CV.model_validate(
        {"education": [{"institution": "Örnek Üniversitesi", "degree": "Lisans"}]}
    )

    with pytest.raises(NoScorableRequirementsError):
        await ScoringService(toy_matcher()).score_with_matches(
            *await prepare(posting, cv), as_of=AS_OF
        )
