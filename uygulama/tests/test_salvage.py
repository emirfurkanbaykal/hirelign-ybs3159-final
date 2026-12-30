"""S8-3: one rejected sentence goes back to the original, not the whole CV (fictional data)."""

import logging

import pytest

from app.core.optimization import FabricatedItem, HallucinationError, RuleViolationError
from app.schemas.cv import CV
from app.schemas.optimization import OptimizedBullet, OptimizedCV
from app.schemas.tailoring import TailoringResult
from app.services.hallucination import build_hallucination_validator
from app.services.optimization import LLMCVGenerator, TailoringService
from app.services.optimization.guards import check_output
from app.services.optimization.salvage import (
    place_of,
    places_of,
    problem_place,
    revert,
    reverted_sentences,
    salvage_answer,
    sentence_count,
)
from app.services.skills import SkillDictionary
from tests.fakes import FakeLLMProvider
from tests.optimization_samples import (
    IMPROVABLE,
    MISSING_CRITICAL,
    good_answer,
    poisoned_answer,
    rewrite_all,
    sample_cv,
    sample_job,
)
from tests.test_decision_engine import scoring_result

pytestmark = pytest.mark.anyio

CV_ = sample_cv()
JOB = sample_job()
SCORING = scoring_result(40, MISSING_CRITICAL, IMPROVABLE)
VALIDATOR = build_hallucination_validator()
BAD = "Packaged services with Docker on AWS."


def service(llm: FakeLLMProvider, retries: int = 1) -> TailoringService:
    return TailoringService(LLMCVGenerator(llm), VALIDATOR, max_retries=retries)


# === the places ========================================================================


@pytest.mark.parametrize(
    ("where", "place"),
    [
        ("summary", "summary"),
        ("summary.text", "summary"),
        ("work_experience[1]", "work_experience[1]"),
        ("work_experience[1].job_title", "work_experience[1]"),
        ("work_experience[0].bullet_points[2]", "work_experience[0].bullet_points[2]"),
        (
            "work_experience[0].bullet_points[2].keywords_used",
            "work_experience[0].bullet_points[2]",
        ),
        ("skills.technical_skills", None),
        ("contact.email", None),
        ("work_experience", None),
        ("summaryx", None),
        ("work_experience[1]x", None),
        ("", None),
    ],
)
def test_place_of(where: str, place: str | None) -> None:
    assert place_of(where) == place


def test_places_of_lists_each_once_and_gives_up_on_an_unknown_one() -> None:
    assert places_of(["summary", "summary", "work_experience[0].bullet_points[1]"]) == [
        "summary",
        "work_experience[0].bullet_points[1]",
    ]
    assert places_of(["summary", "skills.technical_skills"]) is None


def test_problem_place_is_the_text_before_the_colon() -> None:
    assert problem_place("work_experience[0].bullet_points[1]: too long") == (
        "work_experience[0].bullet_points[1]"
    )


# === revert ============================================================================


def answer() -> OptimizedCV:
    return good_answer(CV_)


def test_reverting_the_summary_puts_the_original_back_and_only_that() -> None:
    changed = answer().model_copy(update={"summary": "Something else entirely."})

    fixed, done = revert(changed, CV_, ["summary"])

    assert fixed.summary == CV_.summary and done == ["summary"]
    assert fixed.work_experience == changed.work_experience


def test_reverting_a_bullet_puts_back_the_original_bullet_in_its_place() -> None:
    base = answer()
    fixed, done = revert(base, CV_, ["work_experience[0].bullet_points[0]"])

    original = CV_.work_experience[0].bullet_points
    assert done == ["work_experience[0].bullet_points[0]"]
    assert fixed.work_experience[0].bullet_points[0].text == original[0]
    assert fixed.work_experience[0].bullet_points[0].source_bullets == [0]
    assert fixed.work_experience[0].bullet_points[1:] == base.work_experience[0].bullet_points[1:]
    assert fixed.work_experience[1] == base.work_experience[1]
    assert base.work_experience[0].bullet_points[0].text != original[0]  # the input is unchanged


def test_reverting_a_position_gives_all_its_original_bullets() -> None:
    fixed, done = revert(answer(), CV_, ["work_experience[1]"])

    texts = [b.text for b in fixed.work_experience[1].bullet_points]
    assert texts == CV_.work_experience[1].bullet_points and done == ["work_experience[1]"]


def test_a_position_covers_its_bullets_so_each_is_reverted_once() -> None:
    fixed, done = revert(
        answer(), CV_, ["work_experience[1].bullet_points[0]", "work_experience[1]"]
    )

    assert done == ["work_experience[1]"]
    assert [b.text for b in fixed.work_experience[1].bullet_points] == (
        CV_.work_experience[1].bullet_points
    )


def test_a_bullet_made_of_two_originals_comes_back_as_two_and_later_indexes_still_work() -> None:
    merged = rewrite_all(CV_, lambda text: "Rewritten: " + text)
    first = merged.work_experience[0]
    first.bullet_points = [
        OptimizedBullet(text="Two things in one sentence.", source_bullets=[0, 1]),
        *first.bullet_points[2:],
    ]
    last = len(first.bullet_points) - 1

    fixed, done = revert(
        merged,
        CV_,
        ["work_experience[0].bullet_points[0]", f"work_experience[0].bullet_points[{last}]"],
    )

    texts = [b.text for b in fixed.work_experience[0].bullet_points]
    original = CV_.work_experience[0].bullet_points
    assert texts[:2] == original[:2]  # the two originals of the merged bullet
    assert len(done) == 2
    assert (
        texts[-1] == original[-1]
    )  # the last bullet went back, not the one that moved into its index
    assert all(text.startswith("Rewritten: ") for text in texts[2:-1])  # the others are kept


def test_an_unknown_place_is_ignored() -> None:
    fixed, done = revert(
        answer(), CV_, ["work_experience[9]", "work_experience[0].bullet_points[99]"]
    )

    assert done == [] and fixed == answer()


def test_counts() -> None:
    base = answer()
    total = sentence_count(base, CV_)

    assert total == 1 + sum(len(p.bullet_points) for p in base.work_experience)
    assert reverted_sentences(base, ["summary", "work_experience[0].bullet_points[0]"]) == 2
    assert reverted_sentences(base, ["work_experience[0]"]) == len(
        base.work_experience[0].bullet_points
    )
    assert reverted_sentences(base, []) == 0


# === the service =======================================================================


async def test_one_rejected_sentence_restores_only_itself() -> None:
    llm = FakeLLMProvider(*[poisoned_answer(CV_, BAD, one_sentence=True)] * 2)

    result = await service(llm).tailor(CV_, JOB, SCORING)

    assert result.status == "optimized" and result.fallback_reason is None
    assert result.fallback_items == 1
    assert result.fallback_where == ("work_experience[0].bullet_points[2]",)
    bullets = result.cv.work_experience[0].bullet_points
    assert bullets[2] == CV_.work_experience[0].bullet_points[2]  # back to the original
    assert (
        bullets[0] == good_answer(CV_).work_experience[0].bullet_points[0].text
    )  # still rewritten
    assert "Docker on AWS" not in result.model_dump_json()


async def test_the_old_result_for_a_clean_answer_has_nothing_to_report() -> None:
    result = await service(FakeLLMProvider(good_answer(CV_))).tailor(CV_, JOB, SCORING)

    assert (result.fallback_items, result.fallback_where) == (0, ())


async def test_everything_rejected_is_still_the_whole_original() -> None:
    llm = FakeLLMProvider(*[poisoned_answer(CV_, BAD)] * 3)

    result = await service(llm, retries=2).tailor(CV_, JOB, SCORING)

    assert result.status == "fallback" and result.cv == CV_
    assert result.fallback_where == ()


async def test_a_problem_that_belongs_to_no_sentence_is_a_whole_fallback() -> None:
    data = good_answer(CV_).model_dump()
    data["work_experience"][0]["company"] = "Hooli Inc"  # a changed company: no sentence to blame
    llm = FakeLLMProvider(*[OptimizedCV.model_validate(data)] * 2)

    result = await service(llm).tailor(CV_, JOB, SCORING)

    assert result.status == "fallback" and result.cv == CV_


async def test_the_logs_say_how_many_and_never_what(caplog: pytest.LogCaptureFixture) -> None:
    llm = FakeLLMProvider(*[poisoned_answer(CV_, BAD, one_sentence=True)] * 2)

    with caplog.at_level(logging.DEBUG):
        await service(llm).tailor(CV_, JOB, SCORING)

    logged = " ".join(record.getMessage() for record in caplog.records)
    assert "cv_tailoring_salvaged" in logged
    for text in ("AWS", "Docker", CV_.work_experience[0].bullet_points[2][:15]):
        assert text not in logged


async def test_salvage_gives_up_on_an_error_it_cannot_place() -> None:
    result = await salvage_answer(
        CV_,
        JOB,
        SCORING,
        answer(),
        ValueError("no places"),
        (),
        VALIDATOR,
        SkillDictionary.bundled(),
    )

    assert result is None


async def test_salvage_keeps_what_is_good_and_reports_the_places() -> None:
    bad = poisoned_answer(CV_, BAD, one_sentence=True)
    error = HallucinationError.__new__(HallucinationError)
    try:
        await VALIDATOR.validate_optimized(CV_, bad)
    except HallucinationError as caught:
        error = caught

    done = await salvage_answer(
        CV_, JOB, SCORING, bad, error, (), VALIDATOR, SkillDictionary.bundled()
    )

    assert done is not None
    kept, merged, places = done
    assert places == ["work_experience[0].bullet_points[2]"]
    assert merged.work_experience[0].bullet_points[2] == CV_.work_experience[0].bullet_points[2]
    assert kept.work_experience[0].bullet_points[0].text != CV_.work_experience[0].bullet_points[0]


async def test_a_rule_violation_is_placed_too() -> None:
    error = RuleViolationError(["work_experience[0].bullet_points[1]: too long"])
    bad = answer()

    done = await salvage_answer(
        CV_, JOB, SCORING, bad, error, (), VALIDATOR, SkillDictionary.bundled(), rounds=1
    )

    assert done is not None and done[2] == ["work_experience[0].bullet_points[1]"]


# === the result ========================================================================


def test_fallback_where_must_match_the_count_when_given() -> None:
    TailoringResult(
        status="optimized",
        cv=CV_,
        optimized=answer(),
        attempts=1,
        fallback_items=2,
        fallback_where=("summary", "work_experience[0]"),
    )
    with pytest.raises(ValueError):
        TailoringResult(
            status="optimized",
            cv=CV_,
            optimized=answer(),
            attempts=1,
            fallback_items=2,
            fallback_where=("summary",),
        )
    TailoringResult(
        status="optimized", cv=CV_, optimized=answer(), attempts=1, fallback_items=2
    )  # none given: fine


# === the survivors of the mutation run =================================================


def test_a_reverted_position_gets_its_original_bullets_even_when_all_were_rewritten() -> None:
    rewritten = rewrite_all(CV_, lambda text: "Rewritten: " + text)

    fixed, done = revert(rewritten, CV_, ["work_experience[1]"])

    assert [b.text for b in fixed.work_experience[1].bullet_points] == (
        CV_.work_experience[1].bullet_points
    )
    assert fixed.work_experience[0] == rewritten.work_experience[0] and done == [
        "work_experience[1]"
    ]


def test_a_source_that_another_kept_bullet_covers_is_not_repeated() -> None:
    base = rewrite_all(CV_)
    position = base.work_experience[0]
    position.bullet_points = [
        OptimizedBullet(text="First and second together.", source_bullets=[0, 1]),
        OptimizedBullet(text="Second alone.", source_bullets=[1]),
        *position.bullet_points[2:],
    ]

    fixed, _done = revert(base, CV_, ["work_experience[0].bullet_points[0]"])

    texts = [b.text for b in fixed.work_experience[0].bullet_points]
    original = CV_.work_experience[0].bullet_points
    assert texts[0] == original[0] and texts[1] == "Second alone."  # 1 is not repeated
    assert len(texts) == len(position.bullet_points)


def test_a_source_that_does_not_exist_is_skipped_not_a_crash() -> None:
    base = rewrite_all(CV_)
    base.work_experience[0].bullet_points[0] = OptimizedBullet(
        text="Made up source.", source_bullets=[0, 99]
    )

    fixed, done = revert(base, CV_, ["work_experience[0].bullet_points[0]"])

    assert done and fixed.work_experience[0].bullet_points[0].text == (
        CV_.work_experience[0].bullet_points[0]
    )


def test_places_of_nothing_is_an_empty_list() -> None:
    assert places_of([]) == []


def test_the_summary_is_not_counted_when_the_cv_has_none() -> None:
    bare = CV_.model_copy(update={"summary": None})
    base = rewrite_all(CV_)

    assert base.summary and sentence_count(base, bare) == sentence_count(base, CV_) - 1


async def hallucination_of(bad: OptimizedCV) -> HallucinationError:
    try:
        await VALIDATOR.validate_optimized(CV_, bad)
    except HallucinationError as caught:
        return caught
    raise AssertionError("the answer was not rejected")


async def test_a_problem_found_after_the_first_revert_is_repaired_in_a_second_round() -> None:
    bad = poisoned_answer(CV_, BAD, one_sentence=True)
    bad.work_experience[1].bullet_points[0] = OptimizedBullet(
        text="Maintained internal REST APIs written in Python!", source_bullets=[0]
    )
    error = await hallucination_of(bad)

    done = await salvage_answer(
        CV_, JOB, SCORING, bad, error, (), VALIDATOR, SkillDictionary.bundled(), rounds=3
    )

    assert done is not None
    assert set(done[2]) == {
        "work_experience[0].bullet_points[2]",
        "work_experience[1].bullet_points[0]",
    }
    assert (
        await salvage_answer(
            CV_, JOB, SCORING, bad, error, (), VALIDATOR, SkillDictionary.bundled(), rounds=1
        )
        is None
    )  # one round is not enough: the second problem is still there


async def test_the_rule_problems_found_with_a_hallucination_are_repaired_too() -> None:
    bad = poisoned_answer(CV_, BAD, one_sentence=True)
    bad.work_experience[1].bullet_points[0] = OptimizedBullet(
        text="Maintained internal REST APIs written in Python!", source_bullets=[0]
    )
    error = await hallucination_of(bad)
    problems = tuple(check_output(bad, CV_, JOB, SCORING, SkillDictionary.bundled()))
    assert problems

    done = await salvage_answer(
        CV_, JOB, SCORING, bad, error, problems, VALIDATOR, SkillDictionary.bundled(), rounds=1
    )

    assert done is not None and len(done[2]) == 2


class _RefusesTheMergedCv:
    """Accepts the answer, refuses the merged CV: the last check must still be made."""

    async def validate_optimized(self, cv: CV, optimized: OptimizedCV) -> None:
        return None

    async def validate(self, cv: CV, optimized: CV) -> None:
        raise HallucinationError([FabricatedItem("skill", "x", "skills.technical_skills")])


async def test_a_merged_cv_the_validator_refuses_is_never_returned() -> None:
    bad = poisoned_answer(CV_, BAD, one_sentence=True)
    error = await hallucination_of(bad)

    done = await salvage_answer(
        CV_, JOB, SCORING, bad, error, (), _RefusesTheMergedCv(), SkillDictionary.bundled()
    )

    assert done is None


async def test_the_salvage_applies_the_keyword_limit_it_is_given() -> None:
    bad = poisoned_answer(CV_, BAD, one_sentence=True)
    first = bad.work_experience[0].bullet_points[0]
    first.text = "Built Python APIs: Python services, Python tests and Python tools for 20 teams."
    first.keywords_used = ["Python"]
    error = await hallucination_of(bad)

    async def places(limit: int) -> list[str]:
        done = await salvage_answer(
            CV_,
            JOB,
            SCORING,
            bad,
            error,
            (),
            VALIDATOR,
            SkillDictionary.bundled(),
            max_keyword_mentions=limit,
        )
        assert done is not None
        return done[2]

    assert await places(5) == ["work_experience[0].bullet_points[2]"]
    assert "work_experience[0]" in await places(3)  # found in the second round and put back too
