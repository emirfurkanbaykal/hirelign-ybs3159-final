"""What the match endpoints accept and give: the rules of the schemas themselves."""

import pytest
from pydantic import ValidationError

from app.schemas.match import (
    MAX_JOB_TEXT_FIELD,
    AnalyzeRequest,
    AnalyzeResponse,
    OptimizeRequest,
)
from app.services.decision import DecisionEngine
from tests.optimization_samples import sample_cv, sample_job
from tests.test_decision_engine import scoring_result

CV_ = sample_cv()
JOB = sample_job()


def optimize_request(**changes: object) -> OptimizeRequest:
    values: dict[str, object] = {"cv": CV_, "job": JOB} | changes
    return OptimizeRequest.model_validate(values)


# === the optimize request ===========================================================


@pytest.mark.parametrize("blank", ["", " ", "\n\t  "])
def test_a_blank_company_name_becomes_none(blank: str) -> None:
    assert optimize_request(company_name=blank).company_name is None


def test_a_company_name_is_trimmed_and_kept() -> None:
    assert optimize_request(company_name="  Acme Corp ").company_name == "Acme Corp"
    assert optimize_request().company_name is None


def test_a_company_name_has_a_length_limit() -> None:
    optimize_request(company_name="c" * 120)
    with pytest.raises(ValidationError):
        optimize_request(company_name="c" * 121)


@pytest.mark.parametrize("extra", [{"score": 90}, {"decision": {}}, {"baseline": {}}, {"x": 1}])
def test_the_optimize_request_has_no_place_for_anything_else_least_of_all_a_score(
    extra: dict[str, object],
) -> None:
    with pytest.raises(ValidationError, match="Extra inputs"):
        optimize_request(**extra)


def test_the_optimize_request_needs_a_cv_and_a_job() -> None:
    with pytest.raises(ValidationError):
        OptimizeRequest.model_validate({"cv": CV_})
    with pytest.raises(ValidationError):
        OptimizeRequest.model_validate({"job": JOB})


def test_the_language_is_turkish_by_default_and_only_turkish_or_english() -> None:
    assert optimize_request().language == "tr"
    assert optimize_request(language="en").language == "en"
    with pytest.raises(ValidationError):
        optimize_request(language="de")


def test_a_request_cannot_be_changed_after_it_is_made() -> None:
    with pytest.raises(ValidationError, match="frozen"):
        optimize_request().language = "en"  # type: ignore[misc]


# === the analyze request ============================================================


def analyze_request(**changes: object) -> AnalyzeRequest:
    values: dict[str, object] = {"cv": CV_, "job_text": "A posting."} | changes
    return AnalyzeRequest.model_validate(values)


def test_the_posting_text_is_not_empty_and_has_a_ceiling() -> None:
    analyze_request(job_text="x")
    analyze_request(job_text="x" * MAX_JOB_TEXT_FIELD)
    for bad in ("", "x" * (MAX_JOB_TEXT_FIELD + 1)):
        with pytest.raises(ValidationError):
            analyze_request(job_text=bad)


def test_the_analyze_request_takes_nothing_else() -> None:
    with pytest.raises(ValidationError, match="Extra inputs"):
        analyze_request(score=1)
    assert analyze_request().language == "tr"


# === the analyze answer =============================================================


def test_the_answer_keeps_what_it_is_given_and_cannot_be_changed() -> None:
    scoring = scoring_result(70, ("Kubernetes",))
    answer = AnalyzeResponse(
        job=JOB,
        scoring=scoring,
        decision=DecisionEngine().decide(scoring),
        optimization_allowed=True,
    )

    assert answer.job == JOB and answer.scoring.score == 70
    with pytest.raises(ValidationError, match="frozen"):
        answer.optimization_allowed = False  # type: ignore[misc]
