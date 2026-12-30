"""S7-3: the correction service on the paths of schema v2 (references, leadership, dates...).

The service itself did not change: it works on paths, so the new sections follow the same rules,
bounds and messages as the old ones. These tests prove it. All data is fictional.
"""

import logging
from datetime import datetime, timezone
from typing import Any

import pytest

from app.core.cv import CVCorrectionError
from app.schemas.cv import CV
from app.services.cv import CVCorrectionService
from tests.preservation_samples import full_payload

FIXED_TIME = datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc)
SECRET = "SECRET-CV-CONTENT-7431"


def make_cv() -> CV:
    payload = full_payload()
    payload["skills"]["categories"] = [
        {"name": "Languages", "skills": ["Python"]},
        {"name": "Tools", "skills": ["Docker", "PostgreSQL"]},
    ]
    return CV.model_validate(payload)


@pytest.fixture
def cv() -> CV:
    return make_cv()


@pytest.fixture
def service() -> CVCorrectionService:
    return CVCorrectionService(clock=lambda: FIXED_TIME)


def apply(service: CVCorrectionService, cv: CV, *operations: dict[str, Any]) -> CV:
    return service.apply(cv, list(operations)).cv


def failure(service: CVCorrectionService, cv: CV, *operations: dict[str, Any]) -> CVCorrectionError:
    with pytest.raises(CVCorrectionError) as info:
        service.apply(cv, list(operations))
    return info.value


# === set ==============================================================================


def test_set_changes_a_reference_a_leadership_role_and_a_position_subtitle(
    service: CVCorrectionService, cv: CV
) -> None:
    result = apply(
        service,
        cv,
        {"op": "set", "path": "/references/0/name", "value": "Ada E. Example"},
        {"op": "set", "path": "/references/1/email", "value": "ben.sample@example.com"},
        {"op": "set", "path": "/leadership_and_volunteering/0/role", "value": "President"},
        {"op": "set", "path": "/work_experience/0/subtitle", "value": "Platform team"},
    )

    assert result.references[0].name == "Ada E. Example"
    assert result.references[1].email == "ben.sample@example.com"
    assert result.leadership_and_volunteering[0].role == "President"
    assert result.work_experience[0].subtitle == "Platform team"


def test_set_changes_the_dates_the_role_and_the_supervisor_of_a_project(
    service: CVCorrectionService, cv: CV
) -> None:
    result = apply(
        service,
        cv,
        {"op": "set", "path": "/projects/0/start_date", "value": "Mar 2020"},
        {"op": "set", "path": "/projects/0/end_date", "value": "Present"},
        {"op": "set", "path": "/projects/0/role", "value": "Developer"},
        {"op": "set", "path": "/projects/0/organization_or_supervisor", "value": None},
    )

    project = result.projects[0]
    assert (project.start_date, project.end_date) == ("2020-03", "Present")  # the same date rules
    assert (project.role, project.organization_or_supervisor) == ("Developer", None)


def test_set_replaces_the_summary_with_bullets_one_per_line(
    service: CVCorrectionService, cv: CV
) -> None:
    result = apply(
        service, cv, {"op": "set", "path": "/summary", "value": "Point one.\nPoint two."}
    )

    assert result.summary == "Point one.\nPoint two."


def test_set_replaces_a_whole_skill_group(service: CVCorrectionService, cv: CV) -> None:
    result = apply(
        service,
        cv,
        {
            "op": "set",
            "path": "/skills/categories/1",
            "value": {"name": "Data", "skills": ["PostgreSQL"]},
        },
    )

    assert [(g.name, g.skills) for g in result.skills.categories] == [
        ("Languages", ["Python"]),
        ("Data", ["PostgreSQL"]),
    ]


# === add ==============================================================================


def test_add_appends_or_inserts_a_reference_and_a_leadership_role(
    service: CVCorrectionService, cv: CV
) -> None:
    result = apply(
        service,
        cv,
        {"op": "add", "path": "/references/-", "value": {"name": "Cem Test", "title": "Lead"}},
        {"op": "add", "path": "/references/0", "value": {"name": "Deniz Test"}},
        {"op": "add", "path": "/leadership_and_volunteering/-", "value": {"role": "Volunteer"}},
    )

    assert [r.name for r in result.references] == [
        "Deniz Test",
        "Ada Example",
        "Ben Sample",
        "Cem Test",
    ]
    assert [r.role for r in result.leadership_and_volunteering] == ["Vice President", "Volunteer"]


def test_add_puts_a_skill_group_in_when_its_skills_are_listed(
    service: CVCorrectionService, cv: CV
) -> None:
    result = apply(
        service,
        cv,
        {
            "op": "add",
            "path": "/skills/categories/-",
            "value": {"name": "Other", "skills": ["Docker"]},
        },
    )

    assert [g.name for g in result.skills.categories] == ["Languages", "Tools", "Other"]


def test_a_group_never_shows_a_skill_that_is_not_in_the_skill_list(
    service: CVCorrectionService, cv: CV
) -> None:
    """Schema rule (S7-1): the flat list is the truth, so the unlisted skill is left out."""
    result = apply(
        service,
        cv,
        {
            "op": "add",
            "path": "/skills/categories/-",
            "value": {"name": "Ops", "skills": ["Docker", "Kafka"]},
        },
        {
            "op": "add",
            "path": "/skills/categories/-",
            "value": {"name": "Empty", "skills": ["Kafka"]},
        },
    )

    assert [(g.name, g.skills) for g in result.skills.categories][-1] == ("Ops", ["Docker"])
    assert "Empty" not in [g.name for g in result.skills.categories]  # a group left empty goes


def test_add_can_use_what_an_earlier_operation_of_the_batch_added(
    service: CVCorrectionService, cv: CV
) -> None:
    result = apply(
        service,
        cv,
        {"op": "add", "path": "/skills/technical_skills/-", "value": "Kafka"},
        {
            "op": "add",
            "path": "/skills/categories/-",
            "value": {"name": "Ops", "skills": ["Kafka"]},
        },
    )

    assert result.skills.categories[-1].skills == ["Kafka"]


# === remove ===========================================================================


def test_remove_takes_out_a_reference_a_leadership_role_and_a_skill_group(
    service: CVCorrectionService, cv: CV
) -> None:
    result = apply(
        service,
        cv,
        {"op": "remove", "path": "/references/0"},
        {"op": "remove", "path": "/leadership_and_volunteering/0"},
        {"op": "remove", "path": "/skills/categories/0"},
    )

    assert [r.name for r in result.references] == ["Ben Sample"]
    assert result.leadership_and_volunteering == []
    assert [g.name for g in result.skills.categories] == ["Tools"]


def test_removing_a_skill_from_the_list_takes_it_out_of_its_group_too(
    service: CVCorrectionService, cv: CV
) -> None:
    result = apply(service, cv, {"op": "remove", "path": "/skills/technical_skills/0"})  # Python

    assert result.skills.technical_skills == ["FastAPI", "PostgreSQL", "Docker"]
    assert [(g.name, g.skills) for g in result.skills.categories] == [
        ("Tools", ["Docker", "PostgreSQL"])
    ]  # the group Python was alone in is gone


def test_remove_a_bullet_of_a_leadership_role(service: CVCorrectionService, cv: CV) -> None:
    result = apply(
        service, cv, {"op": "remove", "path": "/leadership_and_volunteering/0/bullet_points/0"}
    )

    assert result.leadership_and_volunteering[0].bullet_points == []


# === move =============================================================================


def test_move_reorders_references_leadership_and_skill_groups(
    service: CVCorrectionService, cv: CV
) -> None:
    result = apply(
        service,
        cv,
        {"op": "move", "from": "/references/1", "path": "/references/0"},
        {"op": "move", "from": "/skills/categories/0", "path": "/skills/categories/1"},
    )

    assert [r.name for r in result.references] == ["Ben Sample", "Ada Example"]
    assert [g.name for g in result.skills.categories] == ["Tools", "Languages"]


def test_move_a_leadership_role_to_the_end(service: CVCorrectionService, cv: CV) -> None:
    added = apply(
        service,
        cv,
        {"op": "add", "path": "/leadership_and_volunteering/-", "value": {"role": "Volunteer"}},
    )

    result = apply(
        service,
        added,
        {
            "op": "move",
            "from": "/leadership_and_volunteering/0",
            "path": "/leadership_and_volunteering/-",
        },
    )

    assert [r.role for r in result.leadership_and_volunteering] == ["Volunteer", "Vice President"]


# === the same errors, with the exact field path =======================================


def test_a_reference_without_a_name_names_the_field(service: CVCorrectionService, cv: CV) -> None:
    error = failure(service, cv, {"op": "add", "path": "/references/-", "value": {"title": "x"}})

    assert error.code == "cv_correction_invalid_value"
    assert "/references/2/name: Field required" in str(error)


def test_a_leadership_entry_must_name_an_organization_or_a_role(
    service: CVCorrectionService, cv: CV
) -> None:
    error = failure(
        service,
        cv,
        {"op": "add", "path": "/leadership_and_volunteering/-", "value": {"bullet_points": ["x"]}},
    )

    assert error.code == "cv_correction_invalid_value"
    assert (
        "/leadership_and_volunteering/1: Value error, "
        "at least one of organization or role is required" in str(error)
    )


def test_a_name_cannot_be_cleared(service: CVCorrectionService, cv: CV) -> None:
    error = failure(service, cv, {"op": "set", "path": "/references/0/name", "value": None})

    assert "/references/0/name" in str(error)


def test_an_unknown_field_of_a_new_entry_is_refused(service: CVCorrectionService, cv: CV) -> None:
    error = failure(
        service, cv, {"op": "add", "path": "/references/-", "value": {"name": "x", "age": 41}}
    )

    assert "/references/2/age: Extra inputs are not permitted" in str(error)


def test_a_position_past_the_end_is_out_of_range_with_the_same_message(
    service: CVCorrectionService, cv: CV
) -> None:
    error = failure(service, cv, {"op": "set", "path": "/references/9/name", "value": "x"})

    assert error.code == "cv_correction_index_out_of_range"
    assert (
        "Operation 0 (set) at /references/9: index 9 is out of range (the list has 2 items)"
        in str(error)
    )


def test_an_unknown_field_name_in_the_path_is_refused(service: CVCorrectionService, cv: CV) -> None:
    error = failure(service, cv, {"op": "set", "path": "/projects/0/budget", "value": "x"})

    assert error.code == "cv_correction_invalid_path"
    assert "there is no field 'budget'" in str(error)


def test_a_group_index_must_be_a_whole_number(service: CVCorrectionService, cv: CV) -> None:
    error = failure(service, cv, {"op": "remove", "path": "/skills/categories/first"})

    assert error.code == "cv_correction_invalid_path"
    assert "a list index must be a whole number" in str(error)


def test_the_batch_limit_is_the_same_for_the_new_paths(cv: CV) -> None:
    small = CVCorrectionService(max_operations=2, clock=lambda: FIXED_TIME)
    operations = [{"op": "set", "path": "/references/0/title", "value": str(n)} for n in range(3)]

    error = failure(small, cv, *operations)

    assert error.code == "cv_correction_too_many_operations"
    assert "A batch may contain at most 2 operations (3 were sent)." in str(error)


# === a batch is all or nothing; nothing is mutated or logged ==========================


def test_a_failing_batch_changes_nothing_and_the_original_is_never_mutated(
    service: CVCorrectionService, cv: CV
) -> None:
    before = cv.model_dump()

    with pytest.raises(CVCorrectionError):
        service.apply(
            cv,
            [
                {"op": "set", "path": "/references/0/name", "value": "Changed"},
                {"op": "remove", "path": "/references/9"},
            ],
        )
    result = apply(service, cv, {"op": "set", "path": "/references/0/name", "value": "Changed"})

    assert cv.model_dump() == before
    assert result.references[0].name == "Changed" and result is not cv


def test_the_change_log_records_the_old_and_the_new_value(
    service: CVCorrectionService, cv: CV
) -> None:
    changes = service.apply(
        cv, [{"op": "set", "path": "/references/0/title", "value": "Director"}]
    ).changes

    assert [(c.operation, c.path, c.old_value, c.new_value) for c in changes] == [
        ("set", "/references/0/title", "Engineering Manager", "Director")
    ]


def test_no_submitted_value_is_logged_or_put_into_an_error(
    caplog: pytest.LogCaptureFixture, service: CVCorrectionService, cv: CV
) -> None:
    with caplog.at_level(logging.DEBUG):
        apply(service, cv, {"op": "set", "path": "/references/0/name", "value": SECRET})
        error = failure(
            service, cv, {"op": "add", "path": "/references/-", "value": {"title": SECRET}}
        )

    assert SECRET not in caplog.text and SECRET not in str(error)
    assert "Ada Example" not in caplog.text
