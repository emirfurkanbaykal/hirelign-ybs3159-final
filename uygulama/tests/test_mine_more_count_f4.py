"""F4 (kırmızı iskelet, architect): 40'tan fazla skora girmeyen koşul sessizce kırpılmaz.

F4-AC-31 (spec/F4-SPEC.md §5.1, E100). ``_texts`` ilk 40 satırı alıp kalanını söylemeden
atıyordu (ET-2b açık maddesi); yanıt artık kırpılan satır sayısını taşır. ``formula.py``
değişmez (E10). Model yok, ağ yok. Veriler kurgusal.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.job_posting import JobPosting
from app.schemas.mine import MAX_MINE_TEXTS, AnalyzeMineResponse
from tests.test_mine_build import build, cv_of, scored_for

pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("documented_formula")]

CONTRACTS = Path(__file__).resolve().parent.parent / "contracts"
EXAMPLES = CONTRACTS / "examples"
PYTHON_CV = {"technical_skills": ["Python"]}
NEW_FIELDS = ("unscored_more_count", "not_counted_more_count")


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def other(n: int) -> list[str]:
    return [f"Örnek koşul {i}" for i in range(1, n + 1)]


def soft(n: int) -> list[str]:
    return [f"Kişisel beceri {i}" for i in range(1, n + 1)]


def posting(n_other: int, n_soft: int) -> JobPosting:
    return JobPosting(
        mandatory_skills=["Python"],
        other_requirements=other(n_other),
        soft_skills=soft(n_soft),
    )


async def test_more_than_forty_unscored_lines_are_counted_not_dropped_silently() -> None:
    assert MAX_MINE_TEXTS == 40
    answer = build(await scored_for(posting(20, 25), cv_of(skills=PYTHON_CV)))

    assert answer.unscored_requirements == (other(20) + soft(25))[:40]  # ilan sırası
    assert answer.unscored_more_count == 5
    assert answer.not_counted_more_count == 0


async def test_more_than_forty_not_counted_lines_are_counted_and_blanks_are_not() -> None:
    names = [f"Örnek ifade {i}" for i in range(1, 43)]
    job = JobPosting(
        mandatory_skills=["Python"], not_counted=[*names[:10], "   ", *names[10:], ""]
    )
    answer = build(await scored_for(job, cv_of(skills=PYTHON_CV)))

    assert answer.not_counted == names[:40]
    assert answer.not_counted_more_count == 2


async def test_exactly_forty_lines_mean_zero_more() -> None:
    answer = build(await scored_for(posting(20, 20), cv_of(skills=PYTHON_CV)))

    assert len(answer.unscored_requirements) == 40
    assert answer.unscored_more_count == 0


def test_the_old_ok_example_stays_valid_with_zero_counts() -> None:
    answer = AnalyzeMineResponse.model_validate(load(EXAMPLES / "analyze-mine.ok.json"))

    assert (answer.unscored_more_count, answer.not_counted_more_count) == (0, 0)


@pytest.mark.parametrize("field", NEW_FIELDS)
@pytest.mark.parametrize("value", [-1, 1.5, "üç"])
def test_a_count_must_be_a_non_negative_integer(field: str, value: Any) -> None:
    data = load(EXAMPLES / "analyze-mine.ok-kosullar.json")
    accepted = AnalyzeMineResponse.model_validate({**data, field: 3})
    assert getattr(accepted, field) == 3
    with pytest.raises(ValidationError):
        AnalyzeMineResponse.model_validate({**data, field: value})


def test_the_contract_file_carries_both_counts_as_optional() -> None:
    schema = load(CONTRACTS / "analyze-mine.v2.schema.json")

    for field in NEW_FIELDS:
        assert field in schema["properties"]
        assert field not in schema.get("required", [])
    assert schema["properties"]["schema_version"]["const"] == 2


@pytest.mark.parametrize("field", NEW_FIELDS)
def test_the_saved_job_body_refuses_the_counts(field: str) -> None:
    from app.schemas.vault import SavedJobWrite

    body = load(EXAMPLES / "saved-job-write.ok.json")
    SavedJobWrite.model_validate(body)  # değiştirilmemiş gövde geçerli
    body["analysis"][field] = 2

    with pytest.raises(ValidationError):
        SavedJobWrite.model_validate(body)
