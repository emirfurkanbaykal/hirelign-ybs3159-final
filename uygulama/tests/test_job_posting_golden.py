"""The job posting parser against the golden set (S2-1 labels, S2-2 parser).

The golden set labels the required and preferred skills and the minimum years of all its 15
postings, in Turkish and English. Here a fake model answers *as written in each posting* and
the parser plus the grounding check must keep every labelled skill in the right list. That
proves two things without a network: the grounding check does not throw away real skills
(Turkish endings, aliases, wrapped lines), and the labels and the parser agree on what a
requirement is. The real model is measured with the same comparison in the live test.
"""

from typing import Any

import pytest

from app.schemas.job_posting import JobPosting
from app.services.job_posting import LLMJobPostingParser, ground_posting
from app.services.languages import is_language_name
from tests.fakes import FakeLLMProvider
from tests.golden_set.checks import mentions
from tests.golden_set.loader import bundled_golden_set
from tests.golden_set.posting_evaluation import (
    PostingComparison,
    compare_posting,
    recall,
    render_comparisons,
)
from tests.golden_set.schema import GoldenCase, SkillLabel
from tests.job_samples import posting_answer

pytestmark = pytest.mark.anyio

GOLDEN = bundled_golden_set()
CASES = GOLDEN.cases
CASE_IDS = [case.id for case in CASES]
BACKEND = GOLDEN.case("partial-backend-missing-kubernetes-en")
# Required: Python, FastAPI, PostgreSQL, Docker, Kubernetes (alias k8s). Preferred: AWS, Redis.


def written_in_the_posting(case: GoldenCase, label: SkillLabel) -> str:
    """The name or alias of ``label`` as the posting spells it."""
    return next(term for term in label.terms if mentions(case.job.description, [term]))


def oracle_answer(case: GoldenCase) -> dict[str, Any]:
    """What a careful model answers: the labelled skills, in the posting's own words."""
    labels = case.job.annotations

    def split(items: tuple[SkillLabel, ...], *, required: bool) -> tuple[list[str], list[Any]]:
        skills: list[str] = []
        languages: list[Any] = []
        for label in items:
            name = written_in_the_posting(case, label)
            if is_language_name(name):  # typed as a spoken language, as the prompt asks
                languages.append({"name": name, "level": None, "required": required})
            else:
                skills.append(name)
        return skills, languages

    mandatory, required_languages = split(labels.required_skills, required=True)
    preferred, optional_languages = split(labels.preferred_skills, required=False)
    return posting_answer(
        title=case.job.title,
        mandatory=mandatory,
        preferred=preferred,
        languages=[*required_languages, *optional_languages],
        years=labels.min_years_experience,
    )


async def parse(case: GoldenCase, answer: dict[str, Any]) -> JobPosting:
    parser = LLMJobPostingParser(
        FakeLLMProvider(answer), max_retries=0, min_chars=20, max_chars=15_000
    )
    return await parser.parse(case.job.description)


# === every golden posting =============================================================


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
async def test_every_labelled_skill_survives_the_parser_in_the_right_list(case: GoldenCase) -> None:
    posting = await parse(case, oracle_answer(case))

    comparison = compare_posting(case, posting)

    assert comparison.passed, render_comparisons([comparison])
    assert comparison.unlabelled == ()
    languages = posting.language_requirements
    assert len(posting.mandatory_skills) + sum(i.required for i in languages) == len(
        case.job.annotations.required_skills
    )
    assert len(posting.preferred_skills) + sum(not i.required for i in languages) == len(
        case.job.annotations.preferred_skills
    )


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
async def test_the_grounding_check_removes_nothing_from_a_faithful_answer(case: GoldenCase) -> None:
    posting = JobPosting.model_validate(oracle_answer(case)["job_posting"])

    result = ground_posting(posting, case.job.description)

    assert result.removed == 0
    assert result.posting == posting


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
async def test_requirements_the_posting_never_states_never_reach_the_result(
    case: GoldenCase,
) -> None:
    answer = oracle_answer(case)
    answer["job_posting"]["mandatory_skills"] += ["COBOL", "Fortran"]
    answer["job_posting"]["preferred_skills"] += ["Haskell"]
    answer["job_posting"]["soft_skills"] = ["Charisma"]

    posting = await parse(case, answer)

    everything = [*posting.mandatory_skills, *posting.preferred_skills, *posting.soft_skills]
    assert not {"COBOL", "Fortran", "Haskell", "Charisma"} & set(everything)
    assert compare_posting(case, posting).passed


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
async def test_a_number_of_years_the_posting_never_states_is_removed(case: GoldenCase) -> None:
    answer = oracle_answer(case)
    answer["job_posting"]["minimum_years_of_experience"] = 47

    posting = await parse(case, answer)

    assert posting.minimum_years_of_experience is None
    assert not compare_posting(case, posting).years_ok  # the label asks for the real number


def test_the_labelled_years_of_every_golden_posting_are_found_in_its_text() -> None:
    for case in CASES:
        years = case.job.annotations.min_years_experience
        assert years is not None
        posting = JobPosting.model_validate(oracle_answer(case)["job_posting"])
        assert (
            ground_posting(posting, case.job.description).posting.minimum_years_of_experience
            == years
        )


# === the comparison itself ===========================================================


def backend_posting(**fields: Any) -> JobPosting:
    base: dict[str, Any] = {
        "mandatory_skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "Kubernetes"],
        "preferred_skills": ["AWS", "Redis"],
        "minimum_years_of_experience": 3,
    }
    return JobPosting.model_validate(base | fields)


def test_a_complete_and_correct_posting_passes() -> None:
    comparison = compare_posting(BACKEND, backend_posting())

    assert comparison.passed
    assert comparison.mandatory_missed == comparison.preferred_missed == comparison.misfiled == ()
    assert comparison.unlabelled == () and comparison.years_ok
    assert (comparison.required_total, comparison.preferred_total) == (5, 2)


def test_a_required_skill_that_was_not_extracted_is_reported() -> None:
    posting = backend_posting(mandatory_skills=["Python", "FastAPI", "PostgreSQL", "Docker"])

    comparison = compare_posting(BACKEND, posting)

    assert not comparison.passed
    assert comparison.mandatory_missed == ("Kubernetes",)


def test_a_preferred_skill_that_was_not_extracted_is_reported() -> None:
    comparison = compare_posting(BACKEND, backend_posting(preferred_skills=["AWS"]))

    assert not comparison.passed and comparison.preferred_missed == ("Redis",)


def test_a_preferred_skill_put_in_the_mandatory_list_is_misfiled() -> None:
    posting = backend_posting(
        mandatory_skills=["Python", "FastAPI", "PostgreSQL", "Docker", "Kubernetes", "AWS"],
        preferred_skills=["Redis"],
    )

    comparison = compare_posting(BACKEND, posting)

    assert not comparison.passed
    assert comparison.misfiled == ("AWS",)
    assert comparison.preferred_missed == ("AWS",)


def test_a_required_skill_put_in_the_preferred_list_is_misfiled() -> None:
    posting = backend_posting(
        mandatory_skills=["Python", "FastAPI", "PostgreSQL", "Docker"],
        preferred_skills=["Kubernetes", "AWS", "Redis"],
    )

    comparison = compare_posting(BACKEND, posting)

    assert comparison.misfiled == ("Kubernetes",)
    assert comparison.mandatory_missed == ("Kubernetes",)
    assert not comparison.passed


@pytest.mark.parametrize(
    "wording", ["k8s", "K8S", "kubernetes", "Kubernetes experience", "  Kubernetes "]
)
def test_a_skill_is_recognised_by_alias_case_and_as_part_of_a_longer_item(wording: str) -> None:
    posting = backend_posting(
        mandatory_skills=["Python", "FastAPI", "PostgreSQL", "Docker", wording]
    )

    assert compare_posting(BACKEND, posting).passed


def test_a_skill_is_not_recognised_inside_a_different_word() -> None:
    posting = backend_posting(
        mandatory_skills=["Python", "FastAPI", "PostgreSQL", "Docker", "Kubernetesish"]
    )

    assert compare_posting(BACKEND, posting).mandatory_missed == ("Kubernetes",)


@pytest.mark.parametrize("years", [None, 0, 2, 4, 10])
def test_the_years_must_be_the_labelled_number(years: int | None) -> None:
    comparison = compare_posting(BACKEND, backend_posting(minimum_years_of_experience=years))

    assert not comparison.years_ok and not comparison.passed


def test_a_case_without_a_years_label_accepts_none_and_zero_only() -> None:
    annotations = BACKEND.job.annotations.model_copy(update={"min_years_experience": None})
    case = BACKEND.model_copy(
        update={"job": BACKEND.job.model_copy(update={"annotations": annotations})}
    )

    assert compare_posting(case, backend_posting(minimum_years_of_experience=None)).years_ok
    assert compare_posting(case, backend_posting(minimum_years_of_experience=0)).years_ok
    assert not compare_posting(case, backend_posting(minimum_years_of_experience=3)).years_ok


def test_skills_the_labels_do_not_mention_are_reported_but_do_not_fail_the_case() -> None:
    posting = backend_posting(
        mandatory_skills=["Python", "FastAPI", "PostgreSQL", "Docker", "Kubernetes", "Linux"]
    )

    comparison = compare_posting(BACKEND, posting)

    assert comparison.passed
    assert comparison.unlabelled == ("Linux",)


def test_recall_counts_found_required_and_preferred_skills_separately() -> None:
    perfect = compare_posting(BACKEND, backend_posting())
    weak = compare_posting(
        BACKEND,
        backend_posting(mandatory_skills=["Python", "FastAPI"], preferred_skills=["AWS"]),
    )

    required_recall, preferred_recall = recall([perfect, weak])

    assert required_recall == pytest.approx((5 + 2) / 10)
    assert preferred_recall == pytest.approx((2 + 1) / 4)


def test_recall_is_none_when_nothing_is_labelled() -> None:
    assert recall([]) == (None, None)


def test_the_summary_names_every_problem_of_every_failing_case() -> None:
    bad = compare_posting(
        BACKEND,
        backend_posting(
            mandatory_skills=["Python", "AWS"],
            preferred_skills=["Redis"],
            minimum_years_of_experience=1,
        ),
    )
    good = compare_posting(BACKEND, backend_posting())

    text = "\n".join(render_comparisons([good, bad]))

    assert "Postings: 2 · passed: 1" in text
    assert BACKEND.id in text
    assert "required skills not found: ['FastAPI', 'PostgreSQL', 'Docker', 'Kubernetes']" in text
    assert "preferred skills not found: ['AWS']" in text
    assert "in the wrong list: ['AWS']" in text
    assert "minimum years differ from the label" in text


def test_the_summary_of_a_clean_run_has_no_problem_lines() -> None:
    comparisons: list[PostingComparison] = [compare_posting(BACKEND, backend_posting())]

    lines = render_comparisons(comparisons)

    assert len(lines) == 1 and "passed: 1" in lines[0] and "required-skill recall: 100%" in lines[0]
    assert render_comparisons([])[0].endswith("misfiled: 0")
    assert "n/a" in render_comparisons([])[0]
