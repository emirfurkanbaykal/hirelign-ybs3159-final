"""F3 (kırmızı iskelet): ET-2 (E76) ve S6 kenar durumları, motor tarafı.

F3-AC-58 (``not_counted``), F3-AC-59 (``unscored_requirements``), F3-AC-60 (kayıt gövdesi bu
alanları taşımaz), F3-AC-64 … F3-AC-67 (kenar durumlar). ``formula.py`` değişmez (E10): kenar
durum davranışı yanıt ve sunum katmanında. Model yok, ağ yok. Veriler kurgusal.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.job_posting import FieldOfStudy, JobPosting
from app.schemas.mine import AnalyzeMineResponse
from tests.test_mine_build import build, cv_of, scored_for

pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("documented_formula")]

CONTRACTS = Path(__file__).resolve().parent.parent / "contracts"
EXAMPLES = CONTRACTS / "examples"
PYTHON_CV = {"technical_skills": ["Python"]}


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


# --- AC-59: skora girmeyen koşullar yanıtta (KIRMIZI) ------------------------------------


async def test_unscored_requirements_reach_the_answer_in_posting_order() -> None:
    job = JobPosting(
        mandatory_skills=["Python"],
        other_requirements=["Öğrenci veya mezun olmak", "Haftada en az 3 gün çalışabilmek"],
        soft_skills=["Takım çalışması"],
    )
    answer = build(await scored_for(job, cv_of(skills=PYTHON_CV)))

    assert answer.unscored_requirements == [
        "Öğrenci veya mezun olmak",
        "Haftada en az 3 gün çalışabilmek",
        "Takım çalışması",
    ]
    assert [item.requirement for item in answer.requirements] == ["Python"]  # skora yalnız bu


async def test_an_answer_without_extra_requirements_has_empty_lists() -> None:
    job = JobPosting(mandatory_skills=["Python"])
    answer = build(await scored_for(job, cv_of(skills=PYTHON_CV)))

    assert answer.unscored_requirements == []
    assert answer.not_counted == []


# --- AC-58: koşul sayılmayanlar yanıtta (KIRMIZI) ----------------------------------------


async def test_items_not_counted_by_the_reader_reach_the_answer() -> None:
    job = JobPosting(mandatory_skills=["Python"], not_counted=["Psikoloji", "Mimarlık"])
    answer = build(await scored_for(job, cv_of(skills=PYTHON_CV)))

    assert answer.not_counted == ["Psikoloji", "Mimarlık"]


# --- AC-59: sözleşme (KIRMIZI) -----------------------------------------------------------


def test_the_old_ok_example_stays_valid_with_empty_lists() -> None:
    answer = AnalyzeMineResponse.model_validate(load(EXAMPLES / "analyze-mine.ok.json"))

    assert answer.unscored_requirements == [] and answer.not_counted == []


def test_the_conditions_example_is_valid_and_blank_items_are_refused() -> None:
    data = load(EXAMPLES / "analyze-mine.ok-kosullar.json")
    answer = AnalyzeMineResponse.model_validate(data)

    assert answer.unscored_requirements == [
        "Öğrenci veya mezun olmak",
        "Haftada en az 3 gün çalışabilecek olmak",
    ]
    assert answer.not_counted == ["Psikoloji", "Mimarlık", "Yazılım", "Excel"]
    assert [item.loss for item in answer.requirements] == [100]

    for field in ("unscored_requirements", "not_counted"):
        broken = dict(data)
        broken[field] = ["  "]
        with pytest.raises(ValidationError):
            AnalyzeMineResponse.model_validate(broken)


def test_the_contract_file_carries_both_new_fields_as_optional() -> None:
    schema = load(CONTRACTS / "analyze-mine.v2.schema.json")

    for field in ("unscored_requirements", "not_counted"):
        assert field in schema["properties"]
        assert field not in schema.get("required", [])
    assert schema["properties"]["schema_version"]["const"] == 2


# --- AC-60: kayıtlı ilan gövdesi bu alanları taşımaz (koruma) ----------------------------


@pytest.mark.parametrize("field", ["unscored_requirements", "not_counted"])
def test_the_saved_job_body_refuses_the_new_fields(field: str) -> None:
    from app.schemas.vault import SavedJobWrite

    body = load(EXAMPLES / "saved-job-write.ok.json")
    SavedJobWrite.model_validate(body)  # değiştirilmemiş gövde geçerli
    body["analysis"][field] = ["Öğrenci veya mezun olmak"]

    with pytest.raises(ValidationError):
        SavedJobWrite.model_validate(body)


# --- AC-64, AC-66: skorlanabilir koşul 0 (koruma: formül 422 verir) ----------------------


@pytest.mark.parametrize(
    "job",
    [
        JobPosting(minimum_years_of_experience=2),
        JobPosting(other_requirements=["Öğrenci olmak"], soft_skills=["Takım çalışması"]),
    ],
    ids=["yalniz-deneyim-yili", "yalniz-diger-kosullar"],
)
async def test_nothing_scorable_is_the_scoring_error(job: JobPosting) -> None:
    from app.core.scoring import NoScorableRequirementsError

    with pytest.raises(NoScorableRequirementsError) as error:
        await scored_for(job, cv_of(skills=PYTHON_CV))
    assert (error.value.code, error.value.http_status) == ("scoring_no_requirements", 422)


# --- AC-65: skorlanabilir koşul 1, tek koşulun kaybı −100 (koruma) ------------------------


async def test_a_single_missing_requirement_costs_everything_and_is_shown() -> None:
    job = JobPosting(mandatory_skills=["Power BI"], other_requirements=["Öğrenci olmak"])
    answer = build(await scored_for(job, cv_of(skills=PYTHON_CV)))

    assert answer.score == 0 and answer.band == "red"
    assert len(answer.requirements) == 1
    assert answer.requirements[0].loss == 100
    assert answer.requirements[0].status == "missing"


# --- AC-67: CV'nin eğitim bölümü boş (koruma) --------------------------------------------


async def test_a_field_of_study_against_an_empty_education_is_missing_not_near() -> None:
    job = JobPosting(
        mandatory_skills=["Python"],
        field_of_study=FieldOfStudy(
            fields=["Bilgisayar Mühendisliği"], related_accepted=True, required=True
        ),
    )
    answer = build(await scored_for(job, cv_of(skills=PYTHON_CV)))

    [field] = [item for item in answer.requirements if item.type == "field_of_study"]
    assert field.status == "missing"
    assert field.closest is None and field.evidence is None
    assert field.kind == "mandatory" and field.loss > 0
