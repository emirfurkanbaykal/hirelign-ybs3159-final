"""The normalizer against the golden set (S2-1): the synonym pairs of the labels, and a CV and a
posting that must meet on the same canonical forms.

The golden set writes the same skill in several words (``k8s``/``Kubernetes``, ``Makine
Öğrenmesi``/``Machine Learning``) and says which required skills each CV lacks. These tests check
that the normalizer agrees: synonyms of one label become one form, labels never merge with each
other, and the skills a CV is labelled to lack never appear in it by accident.
"""

import pytest

from app.schemas.skill import Skill
from app.services.skills import HybridSkillNormalizer, SkillDictionary
from tests.golden_set.checks import mentions
from tests.golden_set.loader import bundled_golden_set
from tests.golden_set.schema import GoldenCase

pytestmark = pytest.mark.anyio

GOLDEN = bundled_golden_set()
CASES = GOLDEN.cases
CASE_IDS = [case.id for case in CASES]
NORMALIZER = HybridSkillNormalizer(SkillDictionary.bundled())


async def canonical_forms(terms: list[str]) -> list[Skill]:
    return await NORMALIZER.normalize(terms)


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
async def test_the_synonyms_of_each_golden_label_become_one_canonical_form(
    case: GoldenCase,
) -> None:
    labels = (*case.job.annotations.required_skills, *case.job.annotations.preferred_skills)

    for label in labels:
        skills = await canonical_forms(list(label.terms))
        forms = {skill.canonical for skill in skills}
        known = {skill.resolution for skill in skills}

        assert len(forms) == 1, f"{label.terms} became {sorted(forms)}"
        assert known in ({"dictionary"}, {"unchanged"}), f"{label.terms} is only partly known"


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
async def test_different_labels_of_one_posting_never_merge(case: GoldenCase) -> None:
    labels = (*case.job.annotations.required_skills, *case.job.annotations.preferred_skills)

    skills = await canonical_forms([label.name for label in labels])

    assert len({skill.canonical for skill in skills}) == len(labels)


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
async def test_skills_the_cv_is_labelled_to_lack_never_appear_in_it_by_accident(
    case: GoldenCase,
) -> None:
    cv_skills = [*case.cv.skills.technical_skills, *case.cv.skills.soft_skills]
    cv_forms = {skill.canonical for skill in await canonical_forms(cv_skills)}

    for name in case.expected_missing_critical_skills:
        [required] = await canonical_forms([name])
        assert required.canonical not in cv_forms, f"{name!r} must stay missing"


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
async def test_required_skills_listed_in_the_cv_meet_the_posting_on_the_same_canonical_form(
    case: GoldenCase,
) -> None:
    cv_skills = [*case.cv.skills.technical_skills, *case.cv.skills.soft_skills]
    cv_forms = {skill.canonical for skill in await canonical_forms(cv_skills)}
    skills_text = "\n".join(cv_skills)
    missing = {name.casefold() for name in case.expected_missing_critical_skills}

    for label in case.job.annotations.required_skills:
        if label.name.casefold() in missing or not mentions(skills_text, label.terms):
            continue  # missing on purpose, or the CV names it only in its bullet points
        forms = {skill.canonical for skill in await canonical_forms(list(label.terms))}
        assert forms <= cv_forms, f"{label.name!r} does not meet the CV's skills"


async def test_a_turkish_cv_and_an_english_posting_meet_on_the_same_skills() -> None:
    case = GOLDEN.case("cross-language-ml-engineer-tr-en")
    cv_forms = {
        skill.canonical
        for skill in await canonical_forms(
            [*case.cv.skills.technical_skills, *case.cv.skills.soft_skills]
        )
    }
    required = await canonical_forms([label.name for label in case.job.annotations.required_skills])

    assert [skill.canonical for skill in required] == [
        "python",
        "machine learning",
        "deep learning",
        "sql",
    ]
    assert {skill.canonical for skill in required} <= cv_forms
    assert (
        "Makine Öğrenmesi" in case.cv.skills.technical_skills
    )  # the CV never says "Machine Learning"


async def test_an_english_cv_and_a_turkish_posting_meet_on_the_same_skills() -> None:
    case = GOLDEN.case("boundary-above-approved-devops-en-tr")
    cv_forms = {
        skill.canonical
        for skill in await canonical_forms(
            [*case.cv.skills.technical_skills, *case.cv.skills.soft_skills]
        )
    }
    required = await canonical_forms([label.name for label in case.job.annotations.required_skills])

    assert {skill.canonical for skill in required} <= cv_forms
