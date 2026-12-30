"""One condition is counted once: a field of study is no skill as well, nor an "other" condition."""

from app.schemas.job_posting import FieldOfStudy, JobPosting
from app.services.job_posting.sections import drop_repeated

TEXT = """Aranan nitelikler
- Üniversitelerin İstatistik, Matematik veya ilgili bölümlerinden mezun
- En az 2 yıl deneyim
- İleri düzeyde SQL bilgisi
"""


def posting(**changes: object) -> JobPosting:
    data: dict[str, object] = {
        "job_title": "Veri Analisti",
        "mandatory_skills": ["İstatistik", "Matematik", "SQL"],
        "preferred_skills": [],
        "other_requirements": ["2 yıl deneyim", "İstatistik veya Matematik mezunu", "Ehliyet"],
        "minimum_years_of_experience": 2,
        "field_of_study": FieldOfStudy(
            fields=["İstatistik", "Matematik"], related_accepted=True, required=True
        ).model_dump(),
    }
    return JobPosting.model_validate(data | changes)


def test_a_field_of_study_is_not_a_skill_and_not_an_unscored_condition_too() -> None:
    read = drop_repeated(posting(), TEXT)

    assert read.mandatory_skills == ["SQL"]
    assert read.other_requirements == ["Ehliyet"]
    assert read.field_of_study is not None and read.minimum_years_of_experience == 2


def test_a_field_that_is_asked_as_a_skill_elsewhere_stays_a_skill() -> None:
    read = drop_repeated(posting(), TEXT + "- İstatistik ile hipotez testi kurabilen\n")

    assert read.mandatory_skills == ["İstatistik", "SQL"]


def test_nothing_goes_when_the_years_and_the_field_are_not_counted() -> None:
    read = drop_repeated(posting(minimum_years_of_experience=None, field_of_study=None), TEXT)

    assert read == posting(minimum_years_of_experience=None, field_of_study=None)


def test_a_condition_that_says_more_than_the_years_stays() -> None:
    more = ["Perakende sektöründe 2 yıl deneyim", "2 yıl ekip yönetmiş olmak"]
    assert drop_repeated(posting(other_requirements=more), TEXT).other_requirements == more
