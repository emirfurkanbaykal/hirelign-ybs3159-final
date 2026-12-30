"""Tests for the keyword-stuffing check: unnatural repetition of a required skill is found."""

import pytest

from app.schemas.cv import CV
from app.schemas.uplift import StuffingReport
from app.services.skills import SkillDictionary
from app.services.uplift import DEFAULT_STUFFING, StuffingConfig, detect_keyword_stuffing
from tests.optimization_samples import sample_cv

DICTIONARY = SkillDictionary.bundled()
ORIGINAL = sample_cv()
KEYWORDS = ["Python", "FastAPI", "PostgreSQL", "Docker"]


def with_bullets(cv: CV, position: int, bullets: list[str]) -> CV:
    copy = cv.model_copy(deep=True)
    copy.work_experience[position].bullet_points = bullets
    return copy


def check(
    optimized: CV,
    keywords: list[str] = KEYWORDS,
    original: CV = ORIGINAL,
    config: StuffingConfig = DEFAULT_STUFFING,
) -> StuffingReport:
    return detect_keyword_stuffing(original, optimized, keywords, DICTIONARY, config)


def found(report: StuffingReport) -> list[tuple[str, int, int, str]]:
    return [(k.keyword, k.mentions, k.allowed, k.where) for k in report.keywords]


# === the 15-times Python example ======================================================


def test_python_repeated_fifteen_times_is_detected_and_penalized() -> None:
    bullet = "Built REST APIs in " + ", ".join(["Python"] * 15) + "."
    optimized = with_bullets(ORIGINAL, 0, [bullet, *ORIGINAL.work_experience[0].bullet_points[1:]])

    report = check(optimized)

    assert report.detected and found(report) == [("Python", 15, 2, "work_experience[0]")]
    assert report.penalty == 5


def test_the_repetition_can_be_spread_over_several_bullets_of_one_position() -> None:
    bullets = [
        "Python services.",
        "More Python services.",
        "Even more Python code.",
        "Python tests.",
    ]

    report = check(with_bullets(ORIGINAL, 0, bullets))

    assert found(report) == [("Python", 4, 2, "work_experience[0]")]


def test_an_honest_cv_is_not_flagged() -> None:
    assert check(ORIGINAL) == StuffingReport(detected=False, keywords=[], penalty=0)


# === the limit: two mentions per position =============================================


@pytest.mark.parametrize(("mentions", "flagged"), [(1, False), (2, False), (3, True), (4, True)])
def test_a_keyword_may_be_named_twice_in_a_position_but_not_three_times(
    mentions: int, flagged: bool
) -> None:
    bullets = [f"Worked on Python task {n}." for n in range(mentions)] + ["Wrote unit tests."]

    assert check(with_bullets(ORIGINAL, 1, bullets)).detected is flagged


def test_repetition_the_original_already_had_is_not_penalized() -> None:
    original = with_bullets(
        ORIGINAL, 0, ["Python APIs.", "Python tools.", "Python tests.", "Python jobs."]
    )

    assert check(original, original=original).detected is False  # four, as the candidate wrote
    more = with_bullets(original, 0, [*original.work_experience[0].bullet_points, "More Python."])
    assert found(check(more, original=original)) == [("Python", 5, 4, "work_experience[0]")]


def test_each_position_has_its_own_allowance() -> None:
    first = with_bullets(ORIGINAL, 0, ["Python APIs.", "Python tools."])
    both = with_bullets(first, 1, ["Python scripts.", "Python tests."])

    assert check(both).detected is False  # two here, two there


# === synonyms, look-alikes, everyday words ============================================


def test_other_names_of_a_keyword_count_for_it() -> None:
    bullets = ["Ran k8s clusters.", "Tuned Kubernetes.", "Fixed K8s upgrades."]

    report = check(with_bullets(ORIGINAL, 0, bullets), keywords=["Kubernetes"])

    assert found(report) == [("Kubernetes", 3, 2, "work_experience[0]")]


def test_a_look_alike_name_is_another_keyword() -> None:
    bullets = ["JavaScript tools.", "JavaScript apps.", "JavaScript tests.", "JavaScript jobs."]

    assert check(with_bullets(ORIGINAL, 0, bullets), keywords=["Java"]).detected is False


def test_everyday_words_that_are_tools_are_only_counted_when_written_like_a_name() -> None:
    lowercase = with_bullets(
        ORIGINAL, 0, ["Go live early.", "Go ahead with plans.", "Will go further."]
    )
    named = with_bullets(
        ORIGINAL, 0, ["Wrote Go services.", "Tested Go code.", "Deployed Go apps."]
    )

    assert check(lowercase, keywords=["Go"]).detected is False
    assert check(named, keywords=["Go"]).detected is True


def test_only_the_keywords_of_the_posting_are_looked_at() -> None:
    bullets = ["Team work.", "Team lead.", "Team plan.", "Team goal.", "Team talk."]

    assert check(with_bullets(ORIGINAL, 0, bullets)).detected is False


def test_a_keyword_that_is_listed_twice_is_checked_once() -> None:
    bullets = ["Python a.", "Python b.", "Python c."]

    report = check(with_bullets(ORIGINAL, 0, bullets), keywords=["Python", "python", "PYTHON"])

    assert len(report.keywords) == 1 and report.penalty == 5


# === the summary, the skill list, the overall density =================================


def test_the_summary_has_its_own_allowance() -> None:
    optimized = ORIGINAL.model_copy(
        update={"summary": "Python developer. Python tools. Python tests."}
    )

    assert found(check(optimized)) == [("Python", 3, 2, "summary")]


def test_a_skill_listed_again_and_again_is_stuffing() -> None:
    optimized = ORIGINAL.model_copy(deep=True)
    optimized.skills.technical_skills = ["Python", "python", "Python 3", "Docker"]

    assert found(check(optimized, keywords=["Python"])) == [("Python", 3, 1, "skills")]


def test_a_skill_listed_once_is_fine() -> None:
    assert check(ORIGINAL, keywords=["Python", "Docker"]).detected is False


def spread(
    count: int, filler: str = "worked on shared internal platform tooling for several teams"
) -> CV:
    positions = [
        {
            "company": f"Company {n}",
            "job_title": "Developer",
            "bullet_points": [f"Docker {filler} number {n}."],
        }
        for n in range(count)
    ]
    return CV.model_validate({"work_experience": positions})


def test_light_repetition_everywhere_is_caught_by_the_density_of_the_whole_cv() -> None:
    plain = CV.model_validate(
        {"work_experience": [
            {"company": f"Company {n}", "job_title": "Developer",
             "bullet_points": [f"Worked on shared internal platform tooling for teams {n}."]}
            for n in range(8)
        ]}
    )  # fmt: skip
    optimized = spread(8)  # one Docker per position: never above two in one place

    report = check(
        optimized,
        keywords=["Docker"],
        original=plain,
        config=StuffingConfig(min_words_for_density=60),
    )

    assert found(report) == [("Docker", 8, 0, "overall")]


def test_the_density_limit_and_its_minimums_can_be_changed() -> None:
    plain = spread(8).model_copy(deep=True)
    for position in plain.work_experience:
        position.bullet_points = [text.replace("Docker ", "") for text in position.bullet_points]
    optimized = spread(8)

    assert check(optimized, ["Docker"], plain, StuffingConfig(max_density=0.5)).detected is False
    assert (
        check(optimized, ["Docker"], plain, StuffingConfig(min_words_for_density=10_000)).detected
        is False
    )
    assert (
        check(optimized, ["Docker"], plain, StuffingConfig(min_mentions_for_density=9)).detected
        is False
    )


def test_a_short_cv_is_not_judged_by_density() -> None:
    assert check(spread(5), ["Docker"], spread(5)).detected is False


def test_density_that_the_original_already_had_is_not_penalized() -> None:
    full = spread(8)

    assert check(full, ["Docker"], full, StuffingConfig(min_words_for_density=60)).detected is False


# === the penalty ======================================================================


def stuffed_cv(keywords: list[str]) -> CV:
    bullets = [f"{word} one. {word} two. {word} three." for word in keywords]
    return with_bullets(ORIGINAL, 0, bullets)


def test_each_stuffed_keyword_costs_five_points_up_to_twenty_five() -> None:
    names = ["Python", "FastAPI", "Docker", "PostgreSQL", "Kafka", "Redis", "Linux"]
    cv = stuffed_cv(names)

    reports = [check(cv, names[:n]) for n in (1, 2, 5, 6, 7)]

    assert [len(r.keywords) for r in reports] == [1, 2, 5, 6, 7]
    assert [r.penalty for r in reports] == [5, 10, 25, 25, 25]


def test_the_penalty_can_be_switched_off_or_changed() -> None:
    cv = stuffed_cv(["Python", "Docker"])

    assert check(cv, config=StuffingConfig(penalty_per_keyword=0, max_penalty=0)).penalty == 0
    assert check(cv, config=StuffingConfig(penalty_per_keyword=8, max_penalty=30)).penalty == 16


def test_the_check_is_deterministic_and_never_changes_its_input() -> None:
    cv = stuffed_cv(["Python"])
    before = cv.model_dump()

    first = check(cv)

    assert all(check(cv) == first for _ in range(20)) and cv.model_dump() == before


def test_nothing_to_check_gives_a_clean_report() -> None:
    assert check(CV(), keywords=[], original=CV()).detected is False
    assert check(ORIGINAL, keywords=[]).detected is False


@pytest.mark.parametrize(
    "changes",
    [
        {"max_mentions_per_position": 0},
        {"max_density": 0.0},
        {"max_density": 1.5},
        {"min_words_for_density": 0},
        {"min_mentions_for_density": 0},
        {"penalty_per_keyword": -1},
        {"penalty_per_keyword": 10, "max_penalty": 5},
    ],
)
def test_invalid_limits_are_rejected(changes: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        StuffingConfig(**changes)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "bad",
    [
        {"detected": True, "keywords": [], "penalty": 0},
        {"detected": False, "keywords": [], "penalty": 5},
    ],
)
def test_a_report_that_contradicts_itself_is_rejected(bad: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        StuffingReport.model_validate(bad)
