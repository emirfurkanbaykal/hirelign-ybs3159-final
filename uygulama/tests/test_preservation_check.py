"""Tests of the preservation check (S7-2): what the optimized CV lost of the original."""

import random
import re
from collections.abc import Callable
from typing import Any

import pytest

from app.schemas.cv import CV
from app.services.optimization import preservation_check, restore_missing
from app.services.optimization.preservation import (
    LIST_SECTIONS,
    MissingItem,
    fallback_units,
)
from app.services.skills.matching import numbers_in
from tests.preservation_samples import full_cv

ORIGINAL = full_cv()


def damaged(change: Callable[[dict[str, Any]], None]) -> CV:
    """The full CV after ``change`` has been applied to its dumped data."""
    data = ORIGINAL.model_dump(mode="json")
    change(data)
    return CV.model_validate(data)


def kinds(items: list[MissingItem]) -> set[tuple[str, str]]:
    return {(item.kind, item.where) for item in items}


# === nothing lost =====================================================================


def test_an_unchanged_cv_loses_nothing() -> None:
    assert preservation_check(ORIGINAL, ORIGINAL) == []


def test_a_rewritten_cv_that_keeps_every_number_and_date_loses_nothing() -> None:
    def reword(data: dict[str, Any]) -> None:
        position = data["work_experience"][0]
        position["bullet_points"] = [
            "Developed REST APIs in Python with FastAPI for 20 internal teams.",
            "From 12 minutes to 3 minutes: faster reports, thanks to rewritten SQL.",  # reworded
            "Docker packaging of services.",
        ]
        data["summary"] = (
            "Python and Docker backend developer, 4 years, 30% lower hosting costs."  # reworded
        )

    assert preservation_check(ORIGINAL, damaged(reword)) == []


def test_bullets_may_be_merged_and_reordered_inside_a_position() -> None:
    def merge(data: dict[str, Any]) -> None:
        bullets = data["work_experience"][0]["bullet_points"]
        data["work_experience"][0]["bullet_points"] = [bullets[1] + " " + bullets[0]]

    assert preservation_check(ORIGINAL, damaged(merge)) == []


def test_the_decimal_comma_and_the_decimal_point_are_the_same_number() -> None:
    original = full_cv(summary="Improved the rate by 2,5 points.")
    optimized = full_cv(summary="Improved the rate by 2.5 points.")

    assert preservation_check(original, optimized) == []


def test_a_cv_without_a_summary_or_numbers_loses_nothing() -> None:
    bare = CV.model_validate({"contact": {"full_name": "Test Person"}})

    assert preservation_check(bare, bare.model_copy(deep=True)) == []


def test_the_check_is_pure_and_repeatable() -> None:
    before = ORIGINAL.model_dump()
    other = damaged(lambda data: data.update(summary="Developer."))

    first = preservation_check(ORIGINAL, other)
    second = preservation_check(ORIGINAL, other)

    assert first == second and first
    assert ORIGINAL.model_dump() == before


# === numbers ==========================================================================


def test_a_number_lost_from_a_bullet_is_reported_for_its_position() -> None:
    def lose(data: dict[str, Any]) -> None:
        data["work_experience"][0]["bullet_points"][0] = "Built REST APIs in Python with FastAPI."

    assert preservation_check(ORIGINAL, damaged(lose)) == [
        MissingItem("number", "work_experience[0]", "20")
    ]


def test_a_number_that_moved_to_another_bullet_of_the_position_is_not_lost() -> None:
    def move(data: dict[str, Any]) -> None:
        bullets = data["work_experience"][0]["bullet_points"]
        bullets[0] = "Built REST APIs in Python with FastAPI."
        bullets[2] = "Packaged services with Docker for 20 internal teams."

    assert preservation_check(ORIGINAL, damaged(move)) == []


def test_a_number_that_moved_to_another_position_is_lost_for_the_first() -> None:
    def move(data: dict[str, Any]) -> None:
        data["work_experience"][0]["bullet_points"][0] = "Built REST APIs."
        data["work_experience"][1]["bullet_points"][0] += " It served 20 teams."

    assert kinds(preservation_check(ORIGINAL, damaged(move))) == {("number", "work_experience[0]")}


@pytest.mark.parametrize(
    ("section", "index", "path", "number"),
    [
        ("education", 0, "gpa", "3.4"),
        ("projects", 0, "description", "35"),
        ("leadership_and_volunteering", 0, "bullet_points", "80"),
        ("references", 0, "phone", "555"),
    ],
)
def test_a_number_lost_from_any_other_section_is_reported(
    section: str, index: int, path: str, number: str
) -> None:
    def lose(data: dict[str, Any]) -> None:
        entry = data[section][index]
        if isinstance(entry[path], list):
            entry[path] = [re.sub(r"\d+", "many", text) for text in entry[path]]
        else:
            entry[path] = re.sub(r"\d+", "many", entry[path])

    items = preservation_check(ORIGINAL, damaged(lose))

    assert MissingItem("number", f"{section}[{index}]", number) in items
    assert {item.kind for item in items} == {"number"}


def test_the_summary_loses_a_number() -> None:
    items = preservation_check(ORIGINAL, damaged(lambda d: d.update(summary="Python and Docker.")))

    assert [(i.kind, i.where, i.value) for i in items] == [
        ("number", "summary", "30"),
        ("number", "summary", "4"),
    ]


# === the key skills of the summary ====================================================


def test_the_summary_must_keep_the_skills_the_original_summary_names() -> None:
    items = preservation_check(
        ORIGINAL, damaged(lambda d: d.update(summary="Developer, 4 years, saved 30% of costs."))
    )

    assert {(i.kind, i.value) for i in items} == {("skill", "Python"), ("skill", "Docker")}


def test_a_skill_the_original_summary_does_not_name_is_not_required() -> None:
    summary = "Python and Docker developer, 4 years, 30% lower costs."

    assert preservation_check(ORIGINAL, damaged(lambda d: d.update(summary=summary))) == []
    assert "FastAPI" not in ORIGINAL.summary  # type: ignore[operator]


def test_a_summary_that_is_gone_is_a_lost_section() -> None:
    assert preservation_check(ORIGINAL, damaged(lambda d: d.update(summary=None))) == [
        MissingItem("section", "summary", "0 of 1 kept")
    ]


def test_a_cv_that_had_no_summary_may_stay_without() -> None:
    original = full_cv(summary=None)

    assert preservation_check(original, full_cv(summary=None)) == []


# === dates ============================================================================


@pytest.mark.parametrize(
    ("section", "field", "expected"),
    [
        ("work_experience", "start_date", "2022-09"),
        ("work_experience", "end_date", "Present"),
        ("education", "end_date", "2020-06"),
        ("projects", "start_date", "2020-02"),
        ("leadership_and_volunteering", "end_date", "2019-06"),
        ("certifications", "date", "2022-03"),
    ],
)
def test_a_lost_or_changed_date_is_reported(section: str, field: str, expected: str) -> None:
    for new_value in (None, "1999-01"):

        def change(data: dict[str, Any], value: str | None = new_value) -> None:
            data[section][0][field] = value

        assert preservation_check(ORIGINAL, damaged(change)) == [
            MissingItem("date", f"{section}[0]", expected)
        ]


def test_a_date_is_compared_without_case_and_surrounding_spaces() -> None:
    def change(data: dict[str, Any]) -> None:
        data["work_experience"][0]["end_date"] = " present "

    assert preservation_check(ORIGINAL, damaged(change)) == []


# === sections =========================================================================


@pytest.mark.parametrize("section", LIST_SECTIONS)
def test_an_emptied_list_section_is_reported_as_lost(section: str) -> None:
    items = preservation_check(ORIGINAL, damaged(lambda data: data.update({section: []})))

    total = len(getattr(ORIGINAL, section))
    assert MissingItem("section", section, f"0 of {total} kept") in items


def test_one_entry_gone_is_reported_with_the_count_kept() -> None:
    items = preservation_check(
        ORIGINAL, damaged(lambda d: d.update(references=d["references"][:1]))
    )

    assert items == [MissingItem("section", "references", "1 of 2 kept")]


def test_extra_entries_are_not_a_loss() -> None:
    extra = ORIGINAL.model_dump(mode="json")["languages"] + [{"name": "German"}]

    assert preservation_check(ORIGINAL, damaged(lambda d: d.update(languages=extra))) == []


def test_dropped_skills_are_a_lost_section() -> None:
    def drop(data: dict[str, Any]) -> None:
        data["skills"]["technical_skills"] = ["Python"]

    assert preservation_check(ORIGINAL, damaged(drop)) == [
        MissingItem("section", "skills", "2 of 5 kept")
    ]


def test_added_skills_are_not_a_loss_and_skills_are_compared_without_case() -> None:
    def change(data: dict[str, Any]) -> None:
        data["skills"]["technical_skills"] = [
            "python",
            "FASTAPI",
            "PostgreSQL",
            "Docker",
            "Kafka",
        ]

    assert preservation_check(ORIGINAL, damaged(change)) == []


def test_lost_contact_details_are_a_lost_section() -> None:
    def change(data: dict[str, Any]) -> None:
        data["contact"]["phone"] = None

    items = preservation_check(ORIGINAL, damaged(change))

    assert [(i.kind, i.where) for i in items] == [("section", "contact")]
    assert items[0].value == "5 of 6 kept"


# === property: exactly what was removed is what is reported ===========================


def _remove_numbers(text: str, number: str) -> str:
    return re.sub(rf"(?<![\d.,]){re.escape(number)}(?![\d.,]*\d)", "several", text)


@pytest.mark.parametrize("seed", range(40))
def test_exactly_the_removed_numbers_are_reported(seed: int) -> None:
    rng = random.Random(seed)
    data = ORIGINAL.model_dump(mode="json")
    removed: set[tuple[str, str]] = set()
    for index, position in enumerate(data["work_experience"]):
        for number, text in enumerate(position["bullet_points"]):
            for value in sorted(numbers_in(text)):
                if rng.random() < 0.5:
                    text = _remove_numbers(text, value)
                    removed.add((f"work_experience[{index}]", value))
            position["bullet_points"][number] = text
    for value in sorted(numbers_in(SUMMARY_TEXT)):
        if rng.random() < 0.5:
            data["summary"] = _remove_numbers(data["summary"], value)
            removed.add(("summary", value))

    reported = {
        (item.where, item.value)
        for item in preservation_check(ORIGINAL, CV.model_validate(data))
        if item.kind == "number"
    }

    # A number a position says twice only counts as lost when it is gone from every bullet.
    assert reported <= removed
    for where, value in removed - reported:
        assert where.startswith("work_experience")
        index = int(where[len("work_experience[") : -1])
        assert value in numbers_in(" ".join(data["work_experience"][index]["bullet_points"]))


SUMMARY_TEXT = ORIGINAL.summary or ""


@pytest.mark.parametrize("seed", range(40))
def test_exactly_the_removed_dates_are_reported(seed: int) -> None:
    rng = random.Random(seed)
    data = ORIGINAL.model_dump(mode="json")
    removed: set[tuple[str, str]] = set()
    for section in ("work_experience", "education", "projects", "leadership_and_volunteering"):
        for index, entry in enumerate(data[section]):
            for field in ("start_date", "end_date"):
                if entry.get(field) and rng.random() < 0.5:
                    removed.add((f"{section}[{index}]", entry[field]))
                    entry[field] = None
    for index, entry in enumerate(data["certifications"]):
        if rng.random() < 0.5:
            removed.add((f"certifications[{index}]", entry["date"]))
            entry["date"] = None

    reported = {
        (item.where, item.value)
        for item in preservation_check(ORIGINAL, CV.model_validate(data))
        if item.kind == "date"
    }

    assert reported == removed


# === restore_missing / fallback_units =================================================


def test_nothing_missing_gives_an_equal_copy_and_no_restored_items() -> None:
    other = ORIGINAL.model_copy(deep=True)

    result, restored = restore_missing(ORIGINAL, other, [])

    assert restored == [] and result == other and result is not other


def test_only_the_failed_position_goes_back_to_its_original_text() -> None:
    def change(data: dict[str, Any]) -> None:
        data["work_experience"][0]["bullet_points"] = ["Built APIs."]  # lost 20, 12 and 3
        data["work_experience"][1]["bullet_points"] = ["Maintained the REST APIs."]  # fine

    tailored = damaged(change)

    result, restored = restore_missing(ORIGINAL, tailored, preservation_check(ORIGINAL, tailored))

    assert restored == ["work_experience[0]"]
    assert result.work_experience[0] == ORIGINAL.work_experience[0]
    assert result.work_experience[1].bullet_points == ["Maintained the REST APIs."]
    assert preservation_check(ORIGINAL, result) == []


def test_the_summary_goes_back_alone_when_it_loses_a_number_or_a_skill() -> None:
    def change(data: dict[str, Any]) -> None:
        data["summary"] = "A developer."
        data["work_experience"][1]["bullet_points"] = ["Maintained the REST APIs."]

    tailored = damaged(change)

    result, restored = restore_missing(ORIGINAL, tailored, preservation_check(ORIGINAL, tailored))

    assert restored == ["summary"]  # one item, however many numbers and skills it lost
    assert result.summary == ORIGINAL.summary
    assert result.work_experience[1].bullet_points == ["Maintained the REST APIs."]


def test_a_lost_section_comes_back_whole_and_its_entries_are_not_counted_again() -> None:
    def change(data: dict[str, Any]) -> None:
        data["references"] = data["references"][1:]  # the first reference is gone
        data["work_experience"] = data["work_experience"][1:]  # so is the first position

    tailored = damaged(change)
    missing = preservation_check(ORIGINAL, tailored)

    result, restored = restore_missing(ORIGINAL, tailored, missing)

    assert sorted(restored) == ["references", "work_experience"]
    assert result.references == ORIGINAL.references
    assert result.work_experience == ORIGINAL.work_experience
    assert preservation_check(ORIGINAL, result) == []


def test_skills_and_contact_go_back_as_a_whole() -> None:
    def change(data: dict[str, Any]) -> None:
        data["skills"]["soft_skills"] = []
        data["contact"]["email"] = None

    tailored = damaged(change)

    result, restored = restore_missing(ORIGINAL, tailored, preservation_check(ORIGINAL, tailored))

    assert restored == ["skills", "contact"]
    assert result.skills == ORIGINAL.skills and result.contact == ORIGINAL.contact


def test_restoring_does_not_change_its_arguments_or_share_their_objects() -> None:
    tailored = damaged(lambda d: d["references"].clear())
    snapshot = tailored.model_dump()

    result, _ = restore_missing(ORIGINAL, tailored, preservation_check(ORIGINAL, tailored))

    assert tailored.model_dump() == snapshot
    assert result.references[0] is not ORIGINAL.references[0]


def test_fallback_units_list_each_item_once_in_order() -> None:
    missing = [
        MissingItem("number", "work_experience[1]", "5"),
        MissingItem("date", "work_experience[1]", "2020"),
        MissingItem("number", "summary", "3"),
        MissingItem("skill", "summary", "Python"),
        MissingItem("number", "education[0]", "3.4"),
        MissingItem("section", "education", "0 of 2 kept"),
    ]

    assert fallback_units(missing) == ["work_experience[1]", "summary", "education"]


@pytest.mark.parametrize("seed", range(40))
def test_whatever_is_damaged_the_restored_cv_passes_the_check(seed: int) -> None:
    rng = random.Random(seed)
    data = ORIGINAL.model_dump(mode="json")
    if rng.random() < 0.5:
        data["summary"] = rng.choice([None, "A developer.", "Python and Docker, 4 years, 30%."])
    for position in data["work_experience"]:
        if rng.random() < 0.5:
            position["bullet_points"] = ["Reworded."]
        if rng.random() < 0.3:
            position["start_date"] = None
    for section in ("education", "projects", "references", "leadership_and_volunteering"):
        if rng.random() < 0.4:
            data[section] = data[section][: rng.randint(0, len(data[section]))]
    if rng.random() < 0.3:
        data["skills"]["technical_skills"] = []
    if rng.random() < 0.3:
        data["contact"]["phone"] = None
    tailored = CV.model_validate(data)

    result, restored = restore_missing(ORIGINAL, tailored, preservation_check(ORIGINAL, tailored))

    assert preservation_check(ORIGINAL, result) == []
    assert bool(restored) == bool(preservation_check(ORIGINAL, tailored))


def test_the_kept_answer_only_shows_the_summary_and_the_positions_it_holds() -> None:
    from app.services.optimization import reflect_fallback
    from tests.optimization_samples import rewrite_all

    answer = rewrite_all(ORIGINAL)

    assert reflect_fallback(answer, ORIGINAL, ["references", "skills", "education[0]"]) == answer
    assert reflect_fallback(answer, ORIGINAL, []) == answer and answer.summary == ORIGINAL.summary


def test_a_changed_contact_detail_is_a_lost_one() -> None:
    def change(data: dict[str, Any]) -> None:
        data["contact"]["email"] = "someone.else@example.com"

    assert [(i.kind, i.where, i.value) for i in preservation_check(ORIGINAL, damaged(change))] == [
        ("section", "contact", "5 of 6 kept")
    ]


@pytest.mark.parametrize(
    ("first", "second", "same"),
    [
        (" Present ", "present", True),
        ("Ocak 2021", "OCAK 2021", True),
        ("2020-06", "2020-07", False),
        ("2020-06", None, False),
        (None, None, True),
    ],
)
def test_dates_are_compared_without_case_and_surrounding_spaces(
    first: str | None, second: str | None, same: bool
) -> None:
    from app.services.optimization.preservation import _same_date

    assert _same_date(first, second) is same
