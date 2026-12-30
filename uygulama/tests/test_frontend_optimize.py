"""The optimize answer as the page reads it, and the comparison of the two CVs (card S6-4)."""

import copy
from typing import Any

import pytest

from frontend.match import UnexpectedAnswer
from frontend.optimize import compare_cvs, parse_optimize_result
from tests.frontend_helpers import LETTER_TEXT, TAILORED_BULLETS, optimize_body

# === reading the answer ===============================================================


def test_an_optimized_answer_is_read_whole() -> None:
    result = parse_optimize_result(optimize_body())

    assert result.status == "optimized" and result.baseline_score == 65
    assert result.uplift is not None
    assert (result.uplift.original_score, result.uplift.optimized_score) == (65, 90)
    assert result.uplift.delta == 25 and result.uplift.surfaced_skills == ("Docker",)
    assert result.letter is not None and result.letter.text == LETTER_TEXT
    assert result.cv["work_experience"][0]["bullet_points"] == TAILORED_BULLETS


@pytest.mark.parametrize("status", ["unchanged", "fallback"])
def test_an_answer_without_an_uplift_has_no_uplift_and_no_letter(status: str) -> None:
    result = parse_optimize_result(optimize_body(status=status, warning="Kept your original."))

    assert result.uplift is None and result.letter is None
    assert result.warning == "Kept your original."


def test_a_letter_that_could_not_be_written_has_no_text() -> None:
    result = parse_optimize_result(optimize_body(letter_status="unavailable"))

    assert result.letter is not None and result.letter.text is None
    assert result.letter.status == "unavailable" and result.letter.warning


def test_a_fallback_letter_is_still_a_letter_with_a_warning() -> None:
    result = parse_optimize_result(optimize_body(letter_status="fallback"))

    assert result.letter is not None and result.letter.text == LETTER_TEXT
    assert result.letter.warning


def mutated(change: Any) -> dict[str, Any]:
    body = copy.deepcopy(optimize_body())
    change(body)
    return body


@pytest.mark.parametrize(
    "body",
    [
        None,
        [],
        {},
        {"outcome": None},
        {"outcome": {}},
        mutated(lambda b: b["outcome"]["tailoring"].update(status="done")),
        mutated(lambda b: b["outcome"].update(uplift=None)),  # optimized, but no uplift
        mutated(lambda b: b["outcome"]["tailoring"].update(status="unchanged")),  # uplift given
        mutated(lambda b: b["outcome"].update(cv=[])),
        mutated(lambda b: b["outcome"]["uplift"].update(original_score=101)),
        mutated(lambda b: b["outcome"]["uplift"].update(optimized_score=True)),
        mutated(lambda b: b["outcome"]["uplift"].update(delta=3)),  # not after - before
        mutated(lambda b: b["outcome"]["uplift"].update(delta="25")),
        mutated(lambda b: b["outcome"]["uplift"].update(message="  ")),
        mutated(lambda b: b["outcome"]["uplift"].update(surfaced_skills="Docker")),
        mutated(lambda b: b["outcome"]["uplift"].update(surfaced_skills=[1])),
        mutated(lambda b: b["outcome"]["uplift"].update(stuffing={})),
        mutated(lambda b: b["outcome"]["baseline"].update(score=-1)),
        mutated(lambda b: b["outcome"]["cover_letter"].update(status="great")),
        mutated(lambda b: b["outcome"]["cover_letter"].update(letter={"content": ""})),
        mutated(lambda b: b["outcome"]["cover_letter"].update(letter=None)),  # generated, no text
        mutated(lambda b: b["outcome"]["tailoring"].update(warning=5)),
    ],
)
def test_an_answer_that_is_not_what_the_api_promises_is_refused(body: object) -> None:
    with pytest.raises(UnexpectedAnswer):
        parse_optimize_result(body)


def test_an_unavailable_letter_with_a_text_is_refused() -> None:
    body = optimize_body(letter_status="unavailable")
    body["outcome"]["cover_letter"]["letter"] = {"content": "text"}

    with pytest.raises(UnexpectedAnswer):
        parse_optimize_result(body)


# === the comparison ===================================================================


def cv_with(*positions: dict[str, Any], summary: Any = "Summary.") -> dict[str, Any]:
    return {"summary": summary, "work_experience": list(positions)}


def position(title: str, company: str, *bullets: str) -> dict[str, Any]:
    return {"job_title": title, "company": company, "bullet_points": list(bullets)}


def test_each_position_shows_its_bullets_before_and_after() -> None:
    before = cv_with(position("Dev", "Acme", "Built APIs", "Wrote tests"))
    after = cv_with(position("Dev", "Acme", "Built FastAPI services"))

    comparison = compare_cvs(before, after)

    (one,) = comparison.positions
    assert one.title == "Dev at Acme"
    assert one.before == ("Built APIs", "Wrote tests") and one.after == ("Built FastAPI services",)
    assert one.changed and comparison.anything_changed


def test_equal_positions_and_summaries_are_not_changes() -> None:
    cv = cv_with(position("Dev", "Acme", "Built APIs"))

    comparison = compare_cvs(cv, copy.deepcopy(cv))

    assert not comparison.anything_changed and not comparison.summary_changed
    assert not comparison.positions[0].changed


def test_a_changed_summary_alone_is_a_change() -> None:
    comparison = compare_cvs(cv_with(summary="Old."), cv_with(summary="New."))

    assert comparison.summary_changed and comparison.anything_changed
    assert (comparison.summary_before, comparison.summary_after) == ("Old.", "New.")


def test_a_blank_summary_is_no_summary() -> None:
    comparison = compare_cvs(cv_with(summary="  "), cv_with(summary=None))

    assert comparison.summary_before is None and not comparison.summary_changed


def test_a_position_missing_on_one_side_shows_an_empty_side() -> None:
    before = cv_with(position("Dev", "Acme", "A"), position("Intern", "Beta", "B"))
    after = cv_with(position("Dev", "Acme", "A2"))

    comparison = compare_cvs(before, after)

    assert len(comparison.positions) == 2
    assert comparison.positions[1].title == "Intern at Beta"
    assert comparison.positions[1].after == () and comparison.positions[1].changed


def test_the_title_falls_back_when_a_part_is_missing() -> None:
    comparison = compare_cvs(
        cv_with({"company": "Acme", "bullet_points": ["x"]}, {"bullet_points": ["y"]}),
        cv_with({"company": "Acme", "bullet_points": ["x"]}, {"bullet_points": ["y"]}),
    )

    assert [p.title for p in comparison.positions] == ["Acme", "Position"]


@pytest.mark.parametrize("junk", [None, 5, "text", {"x": 1}, [None, 5, "  ", ["x"]]])
def test_odd_shapes_never_crash_the_comparison(junk: Any) -> None:
    odd = {"summary": junk, "work_experience": [junk, {"bullet_points": junk}]}

    comparison = compare_cvs(odd, odd)

    assert not comparison.anything_changed


def test_the_comparison_changes_neither_cv() -> None:
    before = cv_with(position("Dev", "Acme", " Built APIs "))
    after = cv_with(position("Dev", "Acme", "Built better APIs"))
    snapshot = copy.deepcopy((before, after))

    compare_cvs(before, after)

    assert (before, after) == snapshot


# === boundaries and odd inputs (found by mutation testing) =================================


@pytest.mark.parametrize(("before", "after"), [(0, 100), (0, 0), (100, 100)])
def test_scores_at_both_ends_of_the_range_are_read(before: int, after: int) -> None:
    result = parse_optimize_result(optimize_body(before=before, after=after))

    assert result.uplift is not None
    assert (result.uplift.original_score, result.uplift.optimized_score) == (before, after)


def test_a_true_or_false_is_not_a_score() -> None:
    body = optimize_body(before=1, after=26)
    body["outcome"]["uplift"]["original_score"] = True  # 26 - True == 25: only the type is wrong

    with pytest.raises(UnexpectedAnswer):
        parse_optimize_result(body)


def test_a_true_is_not_a_delta() -> None:
    body = optimize_body(before=65, after=66)
    body["outcome"]["uplift"]["delta"] = True  # 66 - 65 == 1 == True

    with pytest.raises(UnexpectedAnswer):
        parse_optimize_result(body)


def test_a_status_the_api_does_not_know_is_refused_even_without_an_uplift() -> None:
    body = optimize_body(status="unchanged")
    body["outcome"]["tailoring"]["status"] = "mystery"

    with pytest.raises(UnexpectedAnswer):
        parse_optimize_result(body)


def test_the_stuffing_flag_is_kept() -> None:
    body = optimize_body()
    body["outcome"]["uplift"]["stuffing"] = {"detected": True, "keywords": [{}], "penalty": 3}

    result = parse_optimize_result(body)

    assert result.uplift is not None and result.uplift.stuffing_detected is True
    assert parse_optimize_result(optimize_body()).uplift.stuffing_detected is False  # type: ignore[union-attr]


def test_bullets_are_trimmed_and_blank_ones_dropped() -> None:
    before = cv_with(position("Dev", "Acme", "  Built APIs  ", "   ", ""))
    after = cv_with(position("Dev", "Acme", "Built APIs"))

    (one,) = compare_cvs(before, after).positions

    assert one.before == ("Built APIs",) and not one.changed


def test_the_title_is_trimmed_and_blank_parts_are_left_out() -> None:
    cv = cv_with({"job_title": "  Dev ", "company": "   ", "bullet_points": ["x"]})

    assert compare_cvs(cv, cv).positions[0].title == "Dev"


def test_the_title_comes_from_the_tailored_position_first_then_the_original() -> None:
    original = cv_with({"job_title": "Old title", "company": "Acme", "bullet_points": ["x"]})
    tailored = cv_with({"job_title": "New title", "company": "Acme", "bullet_points": ["y"]})
    bare = cv_with({"bullet_points": ["y"]})

    assert compare_cvs(original, tailored).positions[0].title == "New title at Acme"
    assert compare_cvs(original, bare).positions[0].title == "Old title at Acme"


# === S7-5: fallback items and the new sections ========================================


@pytest.mark.parametrize(("sent", "read"), [(None, 0), (0, 0), (2, 2)])
def test_the_fallback_count_is_read(sent: int | None, read: int) -> None:
    assert parse_optimize_result(optimize_body(fallback_items=sent)).fallback_items == read


@pytest.mark.parametrize("bad", [-1, True, "2", 1.5, None, [1]])
def test_a_fallback_count_that_is_not_a_count_is_refused(bad: object) -> None:
    body = optimize_body()
    body["outcome"]["tailoring"]["fallback_items"] = bad

    with pytest.raises(UnexpectedAnswer):
        parse_optimize_result(body)


PROJECT = {
    "name": "Bike Forecast",
    "description": "Forecasts demand.",
    "role": "Team lead",
    "organization_or_supervisor": "Supervisor: Prof. X",
    "start_date": "2026-02",
    "end_date": "2026-09",
    "bullet_points": ["Built it.", " "],
}
ROLE = {
    "organization": "Robotics Club",
    "role": "Member",
    "start_date": "2026-07",
    "bullet_points": ["Ran workshops."],
}


def test_projects_are_paired_with_their_role_dates_and_text() -> None:
    after = {**PROJECT, "bullet_points": ["Built it for 3 teams."]}

    diff = compare_cvs({"projects": [PROJECT]}, {"projects": [after]}).projects[0]

    assert diff.title == "Bike Forecast"
    assert diff.detail == "Team lead, Supervisor: Prof. X | 2026-02 – 2026-09"
    assert diff.before == ("Forecasts demand.", "Built it.")
    assert diff.after == ("Forecasts demand.", "Built it for 3 teams.") and diff.changed


@pytest.mark.parametrize(
    ("entry", "detail"),
    [
        ({"name": "P", "start_date": "2026-02"}, "2026-02 –"),
        ({"name": "P", "end_date": "2026"}, "2026"),
        ({"name": "P", "role": "Lead"}, "Lead"),
        (
            {"name": "P", "organization_or_supervisor": "Prof. X", "start_date": "2026-02"},
            "Prof. X | 2026-02 –",
        ),
        ({"name": "P"}, ""),
        ({"name": "P", "role": " ", "start_date": ""}, ""),
    ],
)
def test_a_project_detail_line(entry: dict[str, str], detail: str) -> None:
    assert compare_cvs({"projects": [entry]}, {"projects": [entry]}).projects[0].detail == detail


def test_an_unchanged_project_is_not_a_change() -> None:
    comparison = compare_cvs({"projects": [PROJECT]}, {"projects": [PROJECT]})

    assert not comparison.projects[0].changed and not comparison.anything_changed


def test_a_project_without_a_name_is_called_project() -> None:
    assert compare_cvs({"projects": [{}]}, {"projects": [{}]}).projects[0].title == "Project"


def test_leadership_is_paired_by_place_and_titled_by_role_and_organization() -> None:
    after = {**ROLE, "bullet_points": ["Ran 3 workshops."]}

    diff = compare_cvs(
        {"leadership_and_volunteering": [ROLE]}, {"leadership_and_volunteering": [after]}
    ).leadership[0]

    assert diff.title == "Member at Robotics Club" and diff.detail == "2026-07 –"
    assert diff.before == ("Ran workshops.",) and diff.after == ("Ran 3 workshops.",)
    assert diff.changed


@pytest.mark.parametrize(
    ("entry", "title"),
    [({"role": "Member"}, "Member"), ({"organization": "Club"}, "Club"), ({}, "Role")],
)
def test_a_leadership_title_falls_back(entry: dict[str, str], title: str) -> None:
    comparison = compare_cvs({"leadership_and_volunteering": [entry]}, {})

    assert comparison.leadership[0].title == title


def test_a_position_shows_its_dates_too() -> None:
    position = {
        "company": "Acme",
        "job_title": "Dev",
        "start_date": "2022-01",
        "end_date": "Present",
    }

    assert (
        compare_cvs({"work_experience": [position]}, {"work_experience": [position]})
        .positions[0]
        .detail
        == "2022-01 – Present"
    )


def test_an_entry_with_no_partner_shows_an_empty_side() -> None:
    comparison = compare_cvs({"projects": [PROJECT]}, {})

    assert comparison.projects[0].after == () and comparison.projects[0].changed
    assert comparison.projects[0].title == "Bike Forecast"


def test_skills_are_compared_by_group_then_what_no_group_holds_then_soft_skills() -> None:
    skills = {
        "technical_skills": ["Python", "SQL", "Docker"],
        "soft_skills": ["Teamwork"],
        "categories": [{"name": "Languages", "skills": ["Python", "sql"]}],
    }

    comparison = compare_cvs({"skills": skills}, {"skills": skills})

    assert comparison.skills_before == (
        "Languages: Python, sql",
        "Other: Docker",
        "Soft skills: Teamwork",
    )
    assert not comparison.skills_changed


def test_flat_skills_have_one_technical_line() -> None:
    cv = {"skills": {"technical_skills": ["Python", " "], "soft_skills": []}}

    assert compare_cvs(cv, cv).skills_before == ("Technical skills: Python",)


def test_a_group_that_holds_every_skill_leaves_no_other_line() -> None:
    cv = {
        "skills": {"technical_skills": ["Go"], "categories": [{"name": "Langs", "skills": ["Go"]}]}
    }

    assert compare_cvs(cv, cv).skills_before == ("Langs: Go",)


@pytest.mark.parametrize("skills", [None, "x", [], {}])
def test_odd_skills_are_no_skills(skills: object) -> None:
    assert compare_cvs({"skills": skills}, {"skills": skills}).skills_before == ()


def test_a_skill_change_counts_as_a_change() -> None:
    before = {"skills": {"technical_skills": ["Python"]}}
    after = {"skills": {"technical_skills": ["Python", "Docker"]}}

    comparison = compare_cvs(before, after)

    assert comparison.skills_changed and comparison.anything_changed


def test_references_are_only_counted() -> None:
    refs = [{"name": "A"}, {"name": "B"}]

    comparison = compare_cvs({"references": refs}, {"references": refs})

    assert comparison.references == 2 and not comparison.anything_changed
    assert compare_cvs({}, {}).references == 0
    assert compare_cvs({}, {"references": "x"}).references == 0


def test_the_full_comparison_changes_neither_cv() -> None:
    original = {"projects": [copy.deepcopy(PROJECT)], "skills": {"technical_skills": ["Go"]}}
    optimized = copy.deepcopy(original)
    snapshot = copy.deepcopy((original, optimized))

    compare_cvs(original, optimized)

    assert (original, optimized) == snapshot


def test_a_change_in_one_section_alone_is_a_change() -> None:
    project = {"name": "P", "bullet_points": ["a"]}
    role = {"role": "R", "bullet_points": ["a"]}
    other = {"bullet_points": ["b"]}

    only_project = compare_cvs({"projects": [project]}, {"projects": [{**project, **other}]})
    only_role = compare_cvs(
        {"leadership_and_volunteering": [role]},
        {"leadership_and_volunteering": [{**role, **other}]},
    )
    only_position = compare_cvs(
        {"work_experience": [{"company": "C", "bullet_points": ["a"]}]},
        {"work_experience": [{"company": "C", "bullet_points": ["b"]}]},
    )

    assert only_project.anything_changed and only_role.anything_changed
    assert only_position.anything_changed


def test_references_are_counted_on_the_tailored_side() -> None:
    comparison = compare_cvs(
        {"references": [{"name": "A"}]}, {"references": [{"name": "A"}, {"name": "B"}]}
    )

    assert comparison.references == 2
