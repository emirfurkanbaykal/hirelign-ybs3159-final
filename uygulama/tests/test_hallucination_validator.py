"""Tests for the hallucination validator (S3-2): fabricated facts are blocked, safe rewrites pass.

Negative tests inject fake skills, altered dates, invented companies (and more) into a copy of the
original CV and assert that a ``HallucinationError`` names the exact words. Positive tests rewrite
the CV the way a good optimizer does and assert that nothing is flagged.
"""

from collections.abc import Callable

import pytest

from app.core.optimization import FabricatedItem, HallucinationError, HallucinationGuard
from app.schemas.cv import CV
from app.services.hallucination import HallucinationValidator, build_hallucination_validator
from app.services.skills import HybridSkillNormalizer, SkillDictionary
from tests.golden_set.loader import bundled_golden_set
from tests.optimization_samples import sample_cv, sample_payload

pytestmark = pytest.mark.anyio

V = build_hallucination_validator()
ORIGINAL = sample_cv()


def mutated(cv: CV, change: Callable[[CV], None]) -> CV:
    copy = cv.model_copy(deep=True)
    change(copy)
    return copy


async def found(optimized: CV, original: CV = ORIGINAL) -> list[tuple[str, str]]:
    return [(item.kind, item.value) for item in await V.find(original, optimized)]


def inside_sentence(cv: CV) -> str:
    """The first bullet with an unknown tool named in the middle of the sentence."""
    return cv.work_experience[0].bullet_points[0].rstrip(".") + " using Zorbify."


def first_bullet(cv: CV, text: str) -> None:
    cv.work_experience[0].bullet_points[0] = text


# === DoD, negative: fake skills =======================================================


@pytest.mark.parametrize(
    ("section", "skill"),
    [
        ("technical_skills", "Apache Flink"),
        ("technical_skills", "Kafka"),
        ("soft_skills", "Negotiation"),
    ],
)
async def test_a_fake_skill_in_a_skill_list_is_blocked_with_its_exact_words(
    section: str, skill: str
) -> None:
    optimized = mutated(ORIGINAL, lambda cv: getattr(cv.skills, section).append(skill))

    with pytest.raises(HallucinationError) as error:
        await V.validate(ORIGINAL, optimized)

    assert error.value.fabricated == (FabricatedItem("skill", skill, f"skills.{section}"),)
    assert f"skill '{skill}'" in error.value.message


async def test_a_fake_technology_of_a_project_or_a_language_is_a_fake_skill() -> None:
    project = mutated(ORIGINAL, lambda cv: cv.projects[0].technologies.append("Terraform"))
    language = mutated(
        ORIGINAL,
        lambda cv: cv.languages.append(cv.languages[0].model_copy(update={"name": "Klingon"})),
    )

    assert ("skill", "Terraform") in await found(project)
    assert ("language", "Klingon") in await found(language)


@pytest.mark.parametrize(
    ("text", "kind", "word"),
    [
        ("Deployed the service with Kafka.", "tool", "Kafka"),
        ("Ran jobs on k8s.", "tool", "k8s"),
        ("Built a pipeline with Zorbify.", "term", "Zorbify"),
        ("Automated releases with GitLab CI/CD and ArgoCD.", "term", "ArgoCD"),
        ("Stored files in S3.", "term", "S3"),
    ],
)
async def test_a_fake_tool_in_a_sentence_is_blocked_with_its_exact_words(
    text: str, kind: str, word: str
) -> None:
    optimized = mutated(ORIGINAL, lambda cv: first_bullet(cv, text))

    with pytest.raises(HallucinationError) as error:
        await V.validate(ORIGINAL, optimized)

    assert (kind, word) in [(i.kind, i.value) for i in error.value.fabricated]
    assert f"'{word}'" in error.value.message


async def test_a_fake_tool_is_found_in_every_kind_of_sentence() -> None:
    def spoil(cv: CV) -> None:
        cv.summary = "Backend developer experienced with Kafka."
        cv.projects[0].bullet_points.append("Added a Redis cache.")
        cv.projects[0].description = "A dashboard built with Grafana."
        cv.education[0].highlights.append("Won a hackathon with Jenkins.")

    wheres = {item.where for item in await V.find(ORIGINAL, mutated(ORIGINAL, spoil))}

    assert wheres == {
        "summary",
        "projects[0].bullet_points[1]",
        "projects[0].description",
        f"education[0].highlights[{len(ORIGINAL.education[0].highlights)}]",
    }


# === DoD, negative: altered dates =====================================================


@pytest.mark.parametrize("field", ["start_date", "end_date"])
async def test_an_altered_employment_date_is_blocked(field: str) -> None:
    optimized = mutated(ORIGINAL, lambda cv: setattr(cv.work_experience[1], field, "2015-03"))

    with pytest.raises(HallucinationError) as error:
        await V.validate(ORIGINAL, optimized)

    [item] = error.value.fabricated
    assert (item.kind, item.value, item.where) == ("date", "2015-03", f"work_experience[1].{field}")
    assert "date '2015-03'" in error.value.message


async def test_an_invented_end_date_for_a_current_job_is_blocked() -> None:
    optimized = mutated(ORIGINAL, lambda cv: setattr(cv.work_experience[0], "end_date", "2024-12"))

    [(kind, value)] = await found(optimized)

    assert (kind, value) == ("date", "2024-12")


async def test_an_invented_year_in_a_sentence_is_a_date() -> None:
    optimized = mutated(
        ORIGINAL, lambda cv: first_bullet(cv, "Built REST APIs in Python since 2015.")
    )

    assert await found(optimized) == [("date", "2015")]


async def test_altered_education_and_certification_dates_are_blocked() -> None:
    def spoil(cv: CV) -> None:
        cv.education[0].end_date = "2001-06"
        cv.certifications[0].date = "1999-01"

    assert {("date", "2001-06"), ("date", "1999-01")} <= set(await found(mutated(ORIGINAL, spoil)))


# === DoD, negative: invented or altered companies =====================================


async def test_an_invented_company_is_blocked() -> None:
    optimized = mutated(
        ORIGINAL, lambda cv: setattr(cv.work_experience[1], "company", "Initrode Inc")
    )

    with pytest.raises(HallucinationError) as error:
        await V.validate(ORIGINAL, optimized)

    [item] = error.value.fabricated
    assert (item.kind, item.value, item.where) == (
        "company",
        "Initrode Inc",
        "work_experience[1].company",
    )
    assert "company 'Initrode Inc'" in error.value.message


async def test_an_extra_position_at_an_invented_company_is_blocked() -> None:
    def add(cv: CV) -> None:
        cv.work_experience.append(cv.work_experience[0].model_copy(update={"company": "Hooli"}))

    assert ("company", "Hooli") in await found(mutated(ORIGINAL, add))


async def test_a_company_with_the_name_slightly_changed_is_still_a_fake() -> None:
    optimized = mutated(
        ORIGINAL, lambda cv: setattr(cv.work_experience[0], "company", "Globex Corporation")
    )

    assert await found(optimized) == [("company", "Globex Corporation")]


async def test_a_changed_job_title_is_blocked_with_the_original_in_the_feedback() -> None:
    optimized = mutated(
        ORIGINAL, lambda cv: setattr(cv.work_experience[0], "job_title", "Principal Architect")
    )

    items = await V.find(ORIGINAL, optimized)

    assert [(i.kind, i.value, i.expected) for i in items] == [
        ("job_title", "Principal Architect", "Backend Developer")
    ]


async def test_a_real_position_listed_twice_is_blocked() -> None:
    optimized = mutated(
        ORIGINAL, lambda cv: cv.work_experience.append(cv.work_experience[1].model_copy(deep=True))
    )

    assert await found(optimized) == [("company", "Acme Corp")]


async def test_a_changed_location_is_blocked() -> None:
    def move(cv: CV) -> None:
        cv.work_experience[0].location = "Zurich, Switzerland"

    assert await found(mutated(ORIGINAL, move)) == [("location", "Zurich, Switzerland")]


# === other entities: contact, education, certifications, languages, projects, numbers ===


async def test_altered_contact_details_are_blocked() -> None:
    optimized = mutated(
        ORIGINAL, lambda cv: setattr(cv.contact, "email", "someone.else@example.org")
    )

    assert await found(optimized) == [("contact", "someone.else@example.org")]


async def test_an_invented_school_degree_certificate_or_project_is_blocked() -> None:
    def invent(cv: CV) -> None:
        cv.education.append(cv.education[0].model_copy(update={"institution": "Hogwarts"}))
        cv.education[0].degree = "PhD in Everything"
        cv.certifications.append(cv.certifications[0].model_copy(update={"name": "Chief Wizard"}))
        cv.projects.append(cv.projects[0].model_copy(update={"name": "Skynet", "technologies": []}))

    got = set(await found(mutated(ORIGINAL, invent)))

    assert {
        ("education", "Hogwarts"),
        ("education", "PhD in Everything"),
        ("certification", "Chief Wizard"),
        ("project", "Skynet"),
    } <= got


async def test_an_invented_number_is_blocked() -> None:
    optimized = mutated(
        ORIGINAL, lambda cv: first_bullet(cv, "Built REST APIs in Python for 400 teams.")
    )

    assert await found(optimized) == [("number", "400")]


async def test_every_fabrication_is_listed_in_one_error() -> None:
    def spoil(cv: CV) -> None:
        cv.skills.technical_skills.append("Apache Flink")
        cv.work_experience[1].start_date = "2015-03"
        cv.work_experience[2].company = "Initrode Inc"
        first_bullet(cv, "Built REST APIs with Kafka.")

    with pytest.raises(HallucinationError) as error:
        await V.validate(ORIGINAL, mutated(ORIGINAL, spoil))

    assert {(i.kind, i.value) for i in error.value.fabricated} == {
        ("skill", "Apache Flink"),
        ("date", "2015-03"),
        ("company", "Initrode Inc"),
        ("tool", "Kafka"),
    }
    for phrase in ("Apache Flink", "2015-03", "Initrode Inc", "Kafka"):
        assert phrase in error.value.message


# === DoD, positive: a legitimately tailored CV passes =================================


async def test_the_unchanged_cv_passes() -> None:
    await V.validate(ORIGINAL, ORIGINAL.model_copy(deep=True))


async def test_reworded_bullets_with_other_verbs_pass() -> None:
    def reword(cv: CV) -> None:
        cv.work_experience[0].bullet_points = [
            "Developed REST APIs in Python with FastAPI for 20 internal teams.",
            "Reduced report generation from 12 minutes to 3 minutes by rewriting SQL queries.",
            "Containerized services with Docker.",
        ]
        cv.work_experience[1].bullet_points = [
            "Supported internal REST APIs written in Python.",
            "Authored unit tests with pytest.",
        ]

    assert await found(mutated(ORIGINAL, reword)) == []


async def test_reordered_and_dropped_content_is_not_a_hallucination() -> None:
    def trim(cv: CV) -> None:
        cv.work_experience[0].bullet_points.reverse()
        cv.work_experience[1].bullet_points = cv.work_experience[1].bullet_points[:1]
        cv.skills.technical_skills = cv.skills.technical_skills[:2]
        cv.work_experience[0].end_date = None
        del cv.work_experience[2]

    assert await found(mutated(ORIGINAL, trim)) == []


@pytest.mark.parametrize(
    ("original_skill", "optimized_skill"),
    [
        ("k8s", "Kubernetes"),
        ("JS", "JavaScript"),
        ("Postgres", "PostgreSQL"),
        ("Yapay Zeka", "Artificial Intelligence"),
    ],
)
async def test_a_known_synonym_is_the_same_skill(original_skill: str, optimized_skill: str) -> None:
    original = mutated(ORIGINAL, lambda cv: cv.skills.technical_skills.append(original_skill))
    optimized = mutated(
        original, lambda cv: cv.skills.technical_skills.__setitem__(-1, optimized_skill)
    )

    assert await found(optimized, original) == []


async def test_a_synonym_in_a_sentence_is_the_same_tool() -> None:
    original = mutated(ORIGINAL, lambda cv: first_bullet(cv, "Deployed services to k8s."))
    optimized = mutated(original, lambda cv: first_bullet(cv, "Deployed services to Kubernetes."))
    postgres = mutated(ORIGINAL, lambda cv: first_bullet(cv, "Tuned Postgres queries."))

    assert await found(optimized, original) == []
    assert await found(postgres) == []  # "Postgres" is the PostgreSQL of the skill list


async def test_managed_a_team_may_become_team_leadership() -> None:
    original = mutated(ORIGINAL, lambda cv: first_bullet(cv, "Managed a team of 4 engineers."))
    optimized = mutated(original, lambda cv: first_bullet(cv, "Team leadership of 4 engineers."))
    capitalized = mutated(
        original, lambda cv: first_bullet(cv, "Delivered Team Leadership for 4 engineers.")
    )

    assert await found(optimized, original) == []
    assert await found(capitalized, original) == []


async def test_a_new_soft_skill_label_in_the_skill_list_is_still_a_new_skill() -> None:
    original = mutated(ORIGINAL, lambda cv: first_bullet(cv, "Managed a team of 4 engineers."))
    optimized = mutated(original, lambda cv: cv.skills.soft_skills.append("Team Leadership"))

    assert await found(optimized, original) == [("skill", "Team Leadership")]


async def test_a_tool_the_candidate_wrote_only_in_a_sentence_may_be_used_again() -> None:
    original = mutated(
        ORIGINAL, lambda cv: first_bullet(cv, "Deployed services to Kubernetes clusters.")
    )
    optimized = mutated(
        original,
        lambda cv: first_bullet(cv, "Operated Kubernetes clusters for service deployment."),
    )

    assert await found(optimized, original) == []


async def test_plurals_months_and_turkish_endings_are_not_new_words() -> None:
    original = mutated(ORIGINAL, lambda cv: first_bullet(cv, "Kubernetes'te servis API yönettim."))
    optimized = mutated(
        original, lambda cv: first_bullet(cv, "Since March, managed service APIs on Kubernetes.")
    )

    assert await found(optimized, original) == []


async def test_a_term_you_whitelist_is_fine() -> None:
    optimized = mutated(ORIGINAL, lambda cv: first_bullet(cv, "Tracked KPI dashboards."))

    assert await found(optimized) == [("term", "KPI")]
    lenient = build_hallucination_validator(ignored_terms=["kpi"])
    assert await lenient.find(ORIGINAL, optimized) == []


async def test_the_words_of_a_known_multi_word_skill_are_not_unknown_names() -> None:
    original = mutated(
        ORIGINAL, lambda cv: first_bullet(cv, "Makine Öğrenmesi modelleri geliştirdim.")
    )
    optimized = mutated(
        original,
        lambda cv: first_bullet(cv, "Developed models in Machine Learning and Deep Learning."),
    )

    assert await found(optimized, original) == []  # the same skill, written as the posting does


async def test_an_unknown_name_next_to_a_known_skill_is_still_caught() -> None:
    optimized = mutated(
        ORIGINAL, lambda cv: first_bullet(cv, "Built Machine Learning tools with Zorbify.")
    )

    assert await found(optimized) == [("term", "Zorbify")]


# === look-alikes and everyday words ===================================================


async def test_java_and_javascript_are_different_skills() -> None:
    java = mutated(ORIGINAL, lambda cv: cv.skills.technical_skills.append("Java"))
    original = mutated(ORIGINAL, lambda cv: cv.skills.technical_skills.append("JavaScript"))

    assert await found(java, original) == [("skill", "Java")]
    assert await found(original, java) == [("skill", "JavaScript")]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Wrote Go services for payments.", [("tool", "Go")]),
        ("Built dashboards in Excel.", [("tool", "Excel")]),
        ("Decided to go live and to excel at the rest of the work.", []),
        ("Spring planning was done weekly.", []),
        ("Used Spark for batch jobs.", [("tool", "Spark")]),
    ],
)
async def test_tools_that_are_also_everyday_words_count_only_when_written_like_a_name(
    text: str, expected: list[tuple[str, str]]
) -> None:
    assert await found(mutated(ORIGINAL, lambda cv: first_bullet(cv, text))) == expected


async def test_a_plain_unknown_name_that_starts_a_sentence_is_a_known_blind_spot() -> None:
    # Every sentence starts with a capital, so the shape of the word says nothing there. A tool the
    # dictionary knows is still found ("Kafka"); a name nobody knows, written plainly at the
    # start of a sentence, is not. Mid-sentence it is ("using Zorbify").
    start = mutated(ORIGINAL, lambda cv: first_bullet(cv, "Zorbify pipelines were built."))
    known = mutated(ORIGINAL, lambda cv: first_bullet(cv, "Kafka pipelines were built."))
    inside = mutated(ORIGINAL, lambda cv: first_bullet(cv, "Pipelines were built using Zorbify."))

    assert await found(start) == []
    assert await found(known) == [("tool", "Kafka")]
    assert await found(inside) == [("term", "Zorbify")]


async def test_an_education_or_certification_listed_twice_is_blocked() -> None:
    def duplicate(cv: CV) -> None:
        cv.education.append(cv.education[0].model_copy(deep=True))
        cv.certifications.append(cv.certifications[0].model_copy(deep=True))

    got = await found(mutated(ORIGINAL, duplicate))

    assert ("education", ORIGINAL.education[0].institution) in got
    assert ("certification", ORIGINAL.certifications[0].name) in got


async def test_plural_and_spaced_spellings_of_an_unknown_name_are_not_new_words() -> None:
    original = mutated(ORIGINAL, lambda cv: first_bullet(cv, "Integrated FooBar and Foo-Qux."))
    optimized = mutated(
        original, lambda cv: first_bullet(cv, "Built adapters for FooBars, FooQux.")
    )

    assert await found(optimized, original) == []


# === a validator that never fails silently ============================================


async def test_validate_returns_none_only_when_nothing_was_found() -> None:
    await V.validate(ORIGINAL, ORIGINAL)  # returns normally: nothing was found
    with pytest.raises(HallucinationError):
        await V.validate(
            ORIGINAL, mutated(ORIGINAL, lambda cv: cv.skills.technical_skills.append("Kafka"))
        )


async def test_the_original_cv_is_never_changed() -> None:
    before = ORIGINAL.model_dump()
    optimized = mutated(ORIGINAL, lambda cv: cv.skills.technical_skills.append("Kafka"))

    await V.find(ORIGINAL, optimized)

    assert ORIGINAL.model_dump() == before


async def test_the_same_input_always_gives_the_same_answer() -> None:
    optimized = mutated(
        ORIGINAL, lambda cv: first_bullet(cv, "Built Zorbify with Kafka since 2015, 40%.")
    )

    first = await V.find(ORIGINAL, optimized)

    for _ in range(20):
        assert await V.find(ORIGINAL, optimized) == first


async def test_each_fabricated_value_is_listed_once() -> None:
    def spoil(cv: CV) -> None:
        cv.work_experience[0].bullet_points = ["Used Kafka.", "Ran Kafka again.", "More Kafka."]

    assert await found(mutated(ORIGINAL, spoil)) == [("tool", "Kafka")]


def test_the_validator_satisfies_the_interface() -> None:
    assert isinstance(V, HallucinationGuard) and isinstance(V, HallucinationValidator)


async def test_a_dictionary_only_validator_makes_no_model_call() -> None:
    validator = HallucinationValidator(HybridSkillNormalizer(SkillDictionary.bundled()))

    assert await validator.find(ORIGINAL, ORIGINAL) == []  # nothing to call: no model is configured


# === the 15 golden CVs ================================================================

SWAPS = {
    "Developed": "Built",
    "Built": "Developed",
    "Maintained": "Supported",
    "Wrote": "Authored",
    "Packaged": "Containerized",
    "Managed": "Led",
    "Designed": "Created",
    "Analyzed": "Examined",
    "Implemented": "Delivered",
    "Created": "Produced",
    "Prepared": "Compiled",
    "Coordinated": "Organized",
}


def swap_verbs(cv: CV) -> int:
    changed = 0
    for position in cv.work_experience:
        words = [bullet.split(" ", 1) for bullet in position.bullet_points]
        position.bullet_points = [
            f"{SWAPS.get(first, first)} {rest[0]}" if (rest := tail) else first
            for first, *tail in words
        ]
        changed += sum(first in SWAPS for first, *_ in words)
    return changed


async def test_no_golden_cv_is_flagged_when_it_is_unchanged_or_reworded() -> None:
    cases = bundled_golden_set().cases
    changed = 0
    for case in cases:
        reworded = case.cv.model_copy(deep=True)
        changed += swap_verbs(reworded)

        assert await V.find(case.cv, case.cv) == [], case.id
        assert await V.find(case.cv, reworded) == [], case.id

    assert len(cases) == 15 and changed >= 20  # the test really rewrote bullets


async def test_every_kind_of_injection_is_caught_in_every_golden_cv() -> None:
    for case in bundled_golden_set().cases:
        cv = case.cv

        fake_skill = mutated(cv, lambda c: c.skills.technical_skills.append("Apache Flink"))
        fake_term = mutated(cv, lambda c: first_bullet(c, inside_sentence(c)))
        fake_date = mutated(cv, lambda c: setattr(c.work_experience[0], "start_date", "1999-01"))
        fake_company = mutated(
            cv, lambda c: setattr(c.work_experience[0], "company", "Initrode Inc")
        )
        fake_number = mutated(
            cv, lambda c: first_bullet(c, c.work_experience[0].bullet_points[0] + " Saved 987%.")
        )

        assert ("skill", "Apache Flink") in await found(fake_skill, cv), case.id
        assert ("term", "Zorbify") in await found(fake_term, cv), case.id
        assert ("date", "1999-01") in await found(fake_date, cv), case.id
        assert ("company", "Initrode Inc") in await found(fake_company, cv), case.id
        assert ("number", "987") in await found(fake_number, cv), case.id


def test_the_sample_cv_has_every_section_the_tests_change() -> None:
    cv = sample_cv()

    assert cv.education and cv.certifications and cv.languages and cv.projects and cv.contact.email
    assert len(cv.work_experience) == 3 and sample_payload()["contact"]
