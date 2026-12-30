"""Tests for CVCorrectionService: set / add / remove / move, errors, atomicity, change log."""

import ast
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from app.core.config import Settings
from app.core.cv import CVCorrectionError, CVCorrector
from app.core.exceptions import ValidationAppError
from app.schemas.cv import CV
from app.schemas.cv_corrections import AddOperation, MoveOperation, SetOperation
from app.services.cv import CVCorrectionService, LLMCVParser, build_cv_correction_service
from tests.cv_samples import extraction_answer, mixed_language_cv_payload
from tests.fakes import FakeLLMProvider

ROOT = Path(__file__).resolve().parent.parent
FIXED_TIME = datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc)
SECRET = "SECRET-CV-CONTENT-7431"

Operations = list[dict[str, Any]]


@pytest.fixture
def cv() -> CV:
    """The mixed-language sample CV: two jobs (3 and 1 bullets), 4 skills, 2 languages."""
    return CV.model_validate(mixed_language_cv_payload())


@pytest.fixture
def skills_cv() -> CV:
    """A CV whose only content is the skill list A, B, C, D (easy to read positions)."""
    return CV.model_validate({"skills": {"technical_skills": ["A", "B", "C", "D"]}})


@pytest.fixture
def service() -> CVCorrectionService:
    return CVCorrectionService(clock=lambda: FIXED_TIME)


def skills_of(result_cv: CV) -> list[str]:
    return result_cv.skills.technical_skills


def apply(service: CVCorrectionService, cv: CV, *operations: dict[str, Any]) -> CV:
    return service.apply(cv, list(operations)).cv


def failure(service: CVCorrectionService, cv: CV, *operations: dict[str, Any]) -> CVCorrectionError:
    with pytest.raises(CVCorrectionError) as info:
        service.apply(cv, list(operations))
    return info.value


# === set ===========================================================================


def test_set_replaces_a_field(service: CVCorrectionService, cv: CV) -> None:
    result = apply(service, cv, {"op": "set", "path": "/contact/email", "value": "new@example.com"})

    assert result.contact.email == "new@example.com"
    assert result.contact.full_name == cv.contact.full_name  # nothing else changed
    assert result.work_experience == cv.work_experience


def test_set_reaches_nested_fields_inside_lists(service: CVCorrectionService, cv: CV) -> None:
    result = apply(
        service, cv, {"op": "set", "path": "/work_experience/1/job_title", "value": "Lead"}
    )

    assert [job.job_title for job in result.work_experience] == [
        "Kıdemli Yazılım Mühendisi",
        "Lead",
    ]


def test_set_to_null_clears_an_optional_field(service: CVCorrectionService, cv: CV) -> None:
    result = apply(
        service,
        cv,
        {"op": "set", "path": "/contact/phone", "value": None},
        {"op": "set", "path": "/summary", "value": None},
    )

    assert result.contact.phone is None and result.summary is None


def test_set_replaces_a_list_item(service: CVCorrectionService, skills_cv: CV) -> None:
    result = apply(
        service, skills_cv, {"op": "set", "path": "/skills/technical_skills/1", "value": "X"}
    )

    assert skills_of(result) == ["A", "X", "C", "D"]


def test_set_replaces_a_whole_list(service: CVCorrectionService, cv: CV) -> None:
    result = apply(service, cv, {"op": "set", "path": "/skills/technical_skills", "value": ["Z"]})
    cleared = apply(service, cv, {"op": "set", "path": "/education", "value": []})

    assert skills_of(result) == ["Z"]
    assert cleared.education == []


def test_set_on_an_object_replaces_it_completely(service: CVCorrectionService, cv: CV) -> None:
    result = apply(
        service, cv, {"op": "set", "path": "/contact", "value": {"full_name": "Only Name"}}
    )

    assert result.contact.full_name == "Only Name"
    assert result.contact.email is None and result.contact.phone is None


def test_set_can_replace_a_whole_item(service: CVCorrectionService, cv: CV) -> None:
    job = {"company": "New Co", "job_title": "Dev", "bullet_points": ["Did x"]}

    result = apply(service, cv, {"op": "set", "path": "/work_experience/0", "value": job})

    assert result.work_experience[0].company == "New Co"
    assert result.work_experience[0].end_date is None  # the item was replaced, not merged
    assert result.work_experience[1] == cv.work_experience[1]


def test_values_go_through_the_schema_normalization(service: CVCorrectionService, cv: CV) -> None:
    result = apply(
        service,
        cv,
        {"op": "set", "path": "/work_experience/0/start_date", "value": "Jan 2020"},
        {"op": "set", "path": "/contact/location", "value": "   "},
    )

    assert result.work_experience[0].start_date == "2020-01"
    assert result.contact.location is None


def test_setting_the_same_value_is_a_valid_correction(service: CVCorrectionService, cv: CV) -> None:
    outcome = service.apply(
        cv, [{"op": "set", "path": "/contact/email", "value": cv.contact.email}]
    )

    assert outcome.cv == cv
    assert outcome.changes[0].old_value == outcome.changes[0].new_value


# === add ===========================================================================


@pytest.mark.parametrize(
    ("path_index", "expected"),
    [
        ("0", ["X", "A", "B", "C", "D"]),
        ("2", ["A", "B", "X", "C", "D"]),
        ("4", ["A", "B", "C", "D", "X"]),  # an index equal to the length appends
        ("-", ["A", "B", "C", "D", "X"]),
    ],
)
def test_add_inserts_at_the_given_position(
    service: CVCorrectionService, skills_cv: CV, path_index: str, expected: list[str]
) -> None:
    result = apply(
        service,
        skills_cv,
        {"op": "add", "path": f"/skills/technical_skills/{path_index}", "value": "X"},
    )

    assert skills_of(result) == expected


@pytest.mark.parametrize("path_index", ["0", "-"])
def test_add_into_an_empty_list(service: CVCorrectionService, cv: CV, path_index: str) -> None:
    result = apply(
        service,
        cv,
        {
            "op": "add",
            "path": f"/certifications/{path_index}",
            "value": {"name": "Cloud Practitioner"},
        },
    )

    assert [c.name for c in result.certifications] == ["Cloud Practitioner"]


def test_add_inserts_a_whole_item_and_a_bullet(service: CVCorrectionService, cv: CV) -> None:
    result = apply(
        service,
        cv,
        {
            "op": "add",
            "path": "/education/-",
            "value": {"institution": "Second School", "degree": "MSc"},
        },
        {"op": "add", "path": "/work_experience/1/bullet_points/0", "value": "First bullet now"},
    )

    assert [e.institution for e in result.education] == ["Örnek Üniversitesi", "Second School"]
    assert result.work_experience[1].bullet_points[0] == "First bullet now"
    assert len(result.work_experience[1].bullet_points) == 2


@pytest.mark.parametrize("bad_index", ["5", "99"])
def test_add_beyond_the_end_is_out_of_range(
    service: CVCorrectionService, skills_cv: CV, bad_index: str
) -> None:
    error = failure(
        service,
        skills_cv,
        {"op": "add", "path": f"/skills/technical_skills/{bad_index}", "value": "X"},
    )

    assert error.code == "cv_correction_index_out_of_range"
    assert error.path == f"/skills/technical_skills/{bad_index}"
    assert "accepts 0 to 4" in error.message


@pytest.mark.parametrize("bad_index", ["-1", "01", "x", "1.5", "+1", "٣"])
def test_add_with_a_malformed_index_is_an_invalid_path(
    service: CVCorrectionService, skills_cv: CV, bad_index: str
) -> None:
    error = failure(
        service,
        skills_cv,
        {"op": "add", "path": f"/skills/technical_skills/{bad_index}", "value": "X"},
    )

    assert error.code == "cv_correction_invalid_path"
    assert error.path == f"/skills/technical_skills/{bad_index}"


def test_add_only_works_on_lists(service: CVCorrectionService, cv: CV) -> None:
    error = failure(service, cv, {"op": "add", "path": "/contact/email", "value": "x@example.com"})

    assert error.code == "cv_correction_invalid_path"
    assert "use 'set'" in error.message


def test_add_into_a_missing_parent_names_the_parent(service: CVCorrectionService, cv: CV) -> None:
    error = failure(
        service, cv, {"op": "add", "path": "/work_experience/5/bullet_points/-", "value": "x"}
    )

    assert error.code == "cv_correction_index_out_of_range"
    assert error.path == "/work_experience/5"


# === remove ========================================================================


@pytest.mark.parametrize(
    ("index", "expected"),
    [(0, ["B", "C", "D"]), (1, ["A", "C", "D"]), (3, ["A", "B", "C"])],
)
def test_remove_takes_out_the_item_and_closes_the_gap(
    service: CVCorrectionService, skills_cv: CV, index: int, expected: list[str]
) -> None:
    result = apply(
        service, skills_cv, {"op": "remove", "path": f"/skills/technical_skills/{index}"}
    )

    assert skills_of(result) == expected


def test_remove_can_empty_a_list_and_remove_whole_items(
    service: CVCorrectionService, cv: CV
) -> None:
    result = apply(
        service,
        cv,
        {"op": "remove", "path": "/education/0"},
        {"op": "remove", "path": "/work_experience/1"},
        {"op": "remove", "path": "/work_experience/0/bullet_points/0"},
    )

    assert result.education == []
    assert [job.company for job in result.work_experience] == ["Örnek Teknoloji A.Ş."]
    assert len(result.work_experience[0].bullet_points) == 2


@pytest.mark.parametrize("index", ["4", "10"])
def test_remove_out_of_range(service: CVCorrectionService, skills_cv: CV, index: str) -> None:
    error = failure(
        service, skills_cv, {"op": "remove", "path": f"/skills/technical_skills/{index}"}
    )

    assert error.code == "cv_correction_index_out_of_range"
    assert error.path == f"/skills/technical_skills/{index}"
    assert "the list has 4 items" in error.message


def test_remove_from_an_empty_list(service: CVCorrectionService, cv: CV) -> None:
    error = failure(service, cv, {"op": "remove", "path": "/projects/0"})

    assert error.code == "cv_correction_index_out_of_range"


@pytest.mark.parametrize("path", ["/contact/email", "/education", "/summary"])
def test_remove_only_works_on_list_items(service: CVCorrectionService, cv: CV, path: str) -> None:
    error = failure(service, cv, {"op": "remove", "path": path})

    assert error.code == "cv_correction_invalid_path"
    assert "use 'set' with null" in error.message


def test_remove_does_not_accept_the_end_of_list_marker(
    service: CVCorrectionService, skills_cv: CV
) -> None:
    error = failure(service, skills_cv, {"op": "remove", "path": "/skills/technical_skills/-"})

    assert error.code == "cv_correction_invalid_path"


# === move ==========================================================================


@pytest.mark.parametrize(
    ("source", "target", "expected"),
    [
        (0, "3", ["B", "C", "D", "A"]),
        (0, "2", ["B", "C", "A", "D"]),
        (0, "1", ["B", "A", "C", "D"]),
        (0, "0", ["A", "B", "C", "D"]),
        (3, "0", ["D", "A", "B", "C"]),
        (1, "2", ["A", "C", "B", "D"]),
        (2, "1", ["A", "C", "B", "D"]),
        (1, "-", ["A", "C", "D", "B"]),
        (3, "-", ["A", "B", "C", "D"]),
    ],
)
def test_move_reorders_a_list(
    service: CVCorrectionService, skills_cv: CV, source: int, target: str, expected: list[str]
) -> None:
    result = apply(
        service,
        skills_cv,
        {
            "op": "move",
            "from": f"/skills/technical_skills/{source}",
            "path": f"/skills/technical_skills/{target}",
        },
    )

    assert skills_of(result) == expected


def test_move_target_is_read_after_the_item_was_removed(
    service: CVCorrectionService, skills_cv: CV
) -> None:
    """After taking one of four items out, three remain: index 3 (the end) is the last slot."""
    assert skills_of(
        apply(
            service,
            skills_cv,
            {
                "op": "move",
                "from": "/skills/technical_skills/0",
                "path": "/skills/technical_skills/3",
            },
        )
    ) == ["B", "C", "D", "A"]

    error = failure(
        service,
        skills_cv,
        {"op": "move", "from": "/skills/technical_skills/0", "path": "/skills/technical_skills/4"},
    )

    assert error.code == "cv_correction_index_out_of_range"
    assert error.path == "/skills/technical_skills/4"


def test_move_can_reorder_whole_items(service: CVCorrectionService, cv: CV) -> None:
    result = apply(
        service, cv, {"op": "move", "from": "/work_experience/1", "path": "/work_experience/0"}
    )

    assert [job.company for job in result.work_experience] == [
        "Deneme Yazılım Ltd.",
        "Örnek Teknoloji A.Ş.",
    ]


def test_move_can_put_a_bullet_under_another_job(service: CVCorrectionService, cv: CV) -> None:
    result = apply(
        service,
        cv,
        {
            "op": "move",
            "from": "/work_experience/0/bullet_points/2",
            "path": "/work_experience/1/bullet_points/-",
        },
    )

    assert len(result.work_experience[0].bullet_points) == 2
    assert result.work_experience[1].bullet_points == [
        "Built the invoicing module (e-Fatura entegrasyonu dahil).",
        "Beş kişilik ekibe teknik mentorluk yaptı.",
    ]


def test_move_to_a_list_of_another_type_is_rejected_by_the_schema(
    service: CVCorrectionService, cv: CV
) -> None:
    error = failure(
        service,
        cv,
        {"op": "move", "from": "/work_experience/0/bullet_points/0", "path": "/education/-"},
    )

    assert error.code == "cv_correction_invalid_value"
    assert error.path == "/education/1"  # a text in a list of education entries


def test_move_source_problems(service: CVCorrectionService, skills_cv: CV) -> None:
    out_of_range = failure(
        service,
        skills_cv,
        {"op": "move", "from": "/skills/technical_skills/9", "path": "/skills/technical_skills/0"},
    )
    end_marker = failure(
        service,
        skills_cv,
        {"op": "move", "from": "/skills/technical_skills/-", "path": "/skills/technical_skills/0"},
    )
    not_an_item = failure(
        service, skills_cv, {"op": "move", "from": "/summary", "path": "/skills/technical_skills/0"}
    )

    assert out_of_range.code == "cv_correction_index_out_of_range"
    assert out_of_range.path == "/skills/technical_skills/9"
    assert end_marker.code == "cv_correction_invalid_path"
    assert not_an_item.code == "cv_correction_invalid_path"
    assert "source is not a list item" in not_an_item.message


def test_move_target_must_be_a_list_slot(service: CVCorrectionService, skills_cv: CV) -> None:
    error = failure(
        service, skills_cv, {"op": "move", "from": "/skills/technical_skills/0", "path": "/summary"}
    )

    assert error.code == "cv_correction_invalid_path"
    assert "target is not a list item" in error.message


def test_an_item_cannot_be_moved_into_itself(service: CVCorrectionService, cv: CV) -> None:
    error = failure(
        service,
        cv,
        {"op": "move", "from": "/work_experience/0", "path": "/work_experience/0/bullet_points/0"},
    )

    assert error.code == "cv_correction_invalid_path"
    assert "into itself" in error.message


# === invalid paths =================================================================


@pytest.mark.parametrize(
    ("operation", "code", "path"),
    [
        (
            {"op": "set", "path": "/nonexistent", "value": 1},
            "cv_correction_invalid_path",
            "/nonexistent",
        ),
        (
            {"op": "set", "path": "/contact/salary", "value": "1"},
            "cv_correction_invalid_path",
            "/contact/salary",
        ),
        (
            {"op": "set", "path": "/work_experience/0/salary", "value": "1"},
            "cv_correction_invalid_path",
            "/work_experience/0/salary",
        ),
        (
            {"op": "set", "path": "/work_experience/7/company", "value": "x"},
            "cv_correction_index_out_of_range",
            "/work_experience/7",
        ),
        (
            {"op": "set", "path": "/work_experience/0/bullet_points/9", "value": "x"},
            "cv_correction_index_out_of_range",
            "/work_experience/0/bullet_points/9",
        ),
        (
            {"op": "set", "path": "/work_experience/first/company", "value": "x"},
            "cv_correction_invalid_path",
            "/work_experience/first",
        ),
        (
            {"op": "set", "path": "/work_experience/-1", "value": {}},
            "cv_correction_invalid_path",
            "/work_experience/-1",
        ),
        (
            {"op": "set", "path": "/summary/x", "value": "y"},
            "cv_correction_invalid_path",
            "/summary",
        ),
        (
            {"op": "set", "path": "/summary/x/y", "value": "z"},
            "cv_correction_invalid_path",
            "/summary",
        ),
        (
            {"op": "set", "path": "/contact/email/x", "value": "y"},
            "cv_correction_invalid_path",
            "/contact/email",
        ),
        ({"op": "set", "path": "", "value": {}}, "cv_correction_invalid_operation", ""),
        (
            {"op": "set", "path": "summary", "value": "x"},
            "cv_correction_invalid_operation",
            "summary",
        ),
        (
            {"op": "set", "path": "/contact//email", "value": "x"},
            "cv_correction_invalid_operation",
            "/contact//email",
        ),
        (
            {"op": "set", "path": "/contact/~email", "value": "x"},
            "cv_correction_invalid_operation",
            "/contact/~email",
        ),
        (
            {"op": "remove", "path": "/work_experience/x"},
            "cv_correction_invalid_path",
            "/work_experience/x",
        ),
    ],
)
def test_invalid_paths_are_reported_with_the_exact_path(
    service: CVCorrectionService, cv: CV, operation: dict[str, Any], code: str, path: str
) -> None:
    error = failure(service, cv, operation)

    assert isinstance(error, ValidationAppError)
    assert (error.code, error.http_status) == (code, 422)
    assert error.path == path
    assert error.operation_index == 0
    assert path in error.message


def test_the_failing_operation_is_identified_by_its_position(
    service: CVCorrectionService, cv: CV
) -> None:
    error = failure(
        service,
        cv,
        {"op": "set", "path": "/summary", "value": "ok"},
        {"op": "set", "path": "/contact/email", "value": "ok@example.com"},
        {"op": "remove", "path": "/work_experience/9"},
        {"op": "set", "path": "/contact/phone", "value": None},
    )

    assert error.operation_index == 2
    assert error.message.startswith("Operation 2 (remove) at /work_experience/9")


# === wrong values ==================================================================


@pytest.mark.parametrize(
    ("operation", "bad_path"),
    [
        ({"op": "set", "path": "/contact/email", "value": 123}, "/contact/email"),
        ({"op": "set", "path": "/contact/full_name", "value": ["Ayşe"]}, "/contact/full_name"),
        ({"op": "set", "path": "/contact", "value": "Ayşe Yılmaz"}, "/contact"),
        ({"op": "set", "path": "/summary", "value": 42}, "/summary"),
        ({"op": "set", "path": "/education", "value": "BSc"}, "/education"),
        ({"op": "set", "path": "/education", "value": ["BSc"]}, "/education/0"),
        (
            {"op": "set", "path": "/work_experience/0/bullet_points", "value": "one string"},
            "/work_experience/0/bullet_points",
        ),
        (
            {"op": "set", "path": "/work_experience/0/bullet_points", "value": [1, 2]},
            "/work_experience/0/bullet_points/0",
        ),
        (
            {"op": "set", "path": "/work_experience/0/bullet_points/1", "value": {"text": "x"}},
            "/work_experience/0/bullet_points/1",
        ),
        (
            {"op": "set", "path": "/work_experience/0/start_date", "value": 2020},
            "/work_experience/0/start_date",
        ),
        (
            {"op": "set", "path": "/skills/technical_skills", "value": "Python, SQL"},
            "/skills/technical_skills",
        ),
        ({"op": "set", "path": "/skills", "value": ["Python"]}, "/skills"),
        (
            {
                "op": "set",
                "path": "/work_experience/0",
                "value": {"company": "Acme", "salary": "1"},
            },
            "/work_experience/0/salary",
        ),
        ({"op": "set", "path": "/languages/0/name", "value": None}, "/languages/0/name"),
        ({"op": "set", "path": "/languages/0/name", "value": "  "}, "/languages/0/name"),
        ({"op": "add", "path": "/languages/-", "value": {}}, "/languages/2/name"),
        (
            {"op": "add", "path": "/projects/-", "value": {"description": "no name"}},
            "/projects/0/name",
        ),
        (
            {
                "op": "add",
                "path": "/work_experience/-",
                "value": {"bullet_points": ["no company or title"]},
            },
            "/work_experience/2",
        ),
        ({"op": "add", "path": "/education/-", "value": None}, "/education/1"),
    ],
)
def test_a_value_of_the_wrong_type_names_the_exact_path(
    service: CVCorrectionService, cv: CV, operation: dict[str, Any], bad_path: str
) -> None:
    error = failure(service, cv, operation)

    assert isinstance(error, ValidationAppError)
    assert (error.code, error.http_status) == ("cv_correction_invalid_value", 422)
    assert error.path == bad_path
    assert error.issues and error.issues[0][0] == bad_path and error.issues[0][1]
    assert bad_path in error.message


def test_every_problem_of_the_final_cv_is_reported(service: CVCorrectionService, cv: CV) -> None:
    error = failure(
        service,
        cv,
        {"op": "set", "path": "/contact/email", "value": 1},
        {"op": "set", "path": "/summary", "value": 2},
        {"op": "set", "path": "/contact/phone", "value": 3},
    )

    assert {path for path, _ in error.issues} == {"/contact/email", "/summary", "/contact/phone"}
    assert "(and 2 more problem(s))" in error.message
    assert error.operation_index is None  # the final CV is invalid, not one single step


def test_error_messages_never_contain_submitted_values(
    service: CVCorrectionService, cv: CV
) -> None:
    error = failure(
        service,
        cv,
        {"op": "set", "path": "/contact/email", "value": {"x": SECRET}},
        {"op": "set", "path": "/work_experience/0/bullet_points", "value": SECRET},
    )

    text = error.message + " ".join(f"{path} {reason}" for path, reason in error.issues)
    assert SECRET not in text


# === atomicity =====================================================================


def test_a_batch_with_one_invalid_operation_applies_nothing(
    service: CVCorrectionService, cv: CV
) -> None:
    before = cv.model_dump()

    error = failure(
        service,
        cv,
        {"op": "set", "path": "/summary", "value": "changed"},
        {"op": "add", "path": "/skills/technical_skills/-", "value": "Redis"},
        {"op": "remove", "path": "/work_experience/9"},
    )

    assert error.operation_index == 2
    assert cv.model_dump() == before
    # the service keeps no state: the very same valid batch still works afterwards
    again = apply(service, cv, {"op": "set", "path": "/summary", "value": "changed"})
    assert again.summary == "changed" and cv.summary != "changed"


def test_a_failed_batch_leaves_no_trace_in_later_batches(
    service: CVCorrectionService, cv: CV
) -> None:
    valid = [{"op": "set", "path": "/summary", "value": "changed"}]
    fresh = CVCorrectionService(clock=lambda: FIXED_TIME).apply(cv, valid).cv

    failure(
        service,
        cv,
        {"op": "add", "path": "/skills/technical_skills/-", "value": "LEAKED-SKILL"},
        {"op": "remove", "path": "/work_experience/9"},
    )
    again = service.apply(cv, valid).cv

    assert again == fresh
    assert "LEAKED-SKILL" not in skills_of(again)


def test_the_service_can_be_reused_for_different_cvs(service: CVCorrectionService) -> None:
    first = CV.model_validate({"skills": {"technical_skills": ["A"]}})
    second = CV.model_validate({"skills": {"technical_skills": ["B"]}})

    one = service.apply(first, [{"op": "add", "path": "/skills/technical_skills/-", "value": "X"}])
    two = service.apply(second, [{"op": "add", "path": "/skills/technical_skills/-", "value": "Y"}])

    assert skills_of(one.cv) == ["A", "X"]
    assert skills_of(two.cv) == ["B", "Y"]


def test_a_batch_whose_final_cv_is_invalid_applies_nothing(
    service: CVCorrectionService, cv: CV
) -> None:
    before = cv.model_dump()

    error = failure(
        service,
        cv,
        {"op": "set", "path": "/summary", "value": "fine"},
        {"op": "set", "path": "/contact/email", "value": 123},
    )

    assert error.code == "cv_correction_invalid_value"
    assert cv.model_dump() == before


def test_only_the_final_state_has_to_be_valid(service: CVCorrectionService) -> None:
    only_a_company = CV.model_validate({"work_experience": [{"company": "Acme"}]})

    result = apply(
        service,
        only_a_company,
        {"op": "set", "path": "/work_experience/0/company", "value": None},  # temporarily invalid
        {"op": "set", "path": "/work_experience/0/job_title", "value": "Freelancer"},
    )

    assert result.work_experience[0].company is None
    assert result.work_experience[0].job_title == "Freelancer"


def test_a_batch_that_ends_invalid_after_valid_steps_is_rejected(
    service: CVCorrectionService,
) -> None:
    only_a_company = CV.model_validate({"work_experience": [{"company": "Acme"}]})

    error = failure(
        service, only_a_company, {"op": "set", "path": "/work_experience/0/company", "value": None}
    )

    assert error.path == "/work_experience/0"


def test_a_later_operation_can_use_a_field_that_an_earlier_one_only_implied(
    service: CVCorrectionService, cv: CV
) -> None:
    """A partial item (just a company) is completed with the schema defaults for what follows."""
    result = apply(
        service,
        cv,
        {"op": "add", "path": "/work_experience/-", "value": {"company": "New Co"}},
        {"op": "add", "path": "/work_experience/2/bullet_points/-", "value": "First bullet"},
        {"op": "set", "path": "/work_experience/2/location", "value": "Ankara"},
        {"op": "set", "path": "/contact", "value": {"full_name": "Only Name"}},
        {"op": "set", "path": "/contact/email", "value": "new@example.com"},
        {"op": "add", "path": "/education/-", "value": {"institution": "Second School"}},
        {"op": "set", "path": "/education/1/gpa", "value": "3.0"},
    )

    new_job = result.work_experience[2]
    assert (new_job.company, new_job.bullet_points, new_job.location) == (
        "New Co",
        ["First bullet"],
        "Ankara",
    )
    assert (result.contact.full_name, result.contact.email) == ("Only Name", "new@example.com")
    assert result.education[1].gpa == "3.0"


def test_old_values_come_from_the_stored_form_even_inside_one_batch(
    service: CVCorrectionService, cv: CV
) -> None:
    outcome = service.apply(
        cv,
        [
            {"op": "set", "path": "/work_experience/0/start_date", "value": "Jan 2020"},
            {"op": "set", "path": "/work_experience/0/start_date", "value": "2021"},
        ],
    )

    assert [(e.old_value, e.new_value) for e in outcome.changes] == [
        ("2021-01", "Jan 2020"),
        ("2020-01", "2021"),  # the second step sees what the first one stored
    ]


def test_a_partial_item_that_is_not_valid_yet_cannot_be_addressed_further(
    service: CVCorrectionService, cv: CV
) -> None:
    """Known limit: only a *valid* state is completed with defaults between operations."""
    error = failure(
        service,
        cv,
        {
            "op": "add",
            "path": "/work_experience/-",
            "value": {"location": "Ankara"},
        },  # no company/title
        {"op": "add", "path": "/work_experience/2/bullet_points/-", "value": "x"},
    )

    assert error.code == "cv_correction_invalid_path"
    assert error.path == "/work_experience/2/bullet_points"
    assert error.operation_index == 1


def test_operations_see_the_effect_of_the_ones_before_them(
    service: CVCorrectionService, skills_cv: CV
) -> None:
    result = apply(
        service,
        skills_cv,
        {"op": "remove", "path": "/skills/technical_skills/0"},  # B C D
        {"op": "add", "path": "/skills/technical_skills/0", "value": "X"},  # X B C D
        {
            "op": "move",
            "from": "/skills/technical_skills/3",
            "path": "/skills/technical_skills/1",
        },  # X D B C
        {"op": "set", "path": "/skills/technical_skills/3", "value": "Y"},  # X D B Y
    )

    assert skills_of(result) == ["X", "D", "B", "Y"]


# === the original is never modified ================================================


def test_the_original_cv_is_not_modified_by_a_successful_batch(
    service: CVCorrectionService, cv: CV
) -> None:
    before = cv.model_dump()

    outcome = service.apply(
        cv,
        [
            {"op": "set", "path": "/contact/email", "value": "n@example.com"},
            {"op": "add", "path": "/skills/technical_skills/-", "value": "Redis"},
            {"op": "remove", "path": "/work_experience/0/bullet_points/0"},
            {"op": "move", "from": "/work_experience/1", "path": "/work_experience/0"},
        ],
    )

    assert cv.model_dump() == before
    assert outcome.cv is not cv
    assert outcome.cv != cv


def test_objects_in_the_payload_are_never_modified_by_the_service(
    service: CVCorrectionService, cv: CV
) -> None:
    new_job = {"company": "New Co", "bullet_points": ["first"]}
    new_contact = {"full_name": "Name", "email": "a@example.com"}
    snapshot = ({"company": "New Co", "bullet_points": ["first"]}, dict(new_contact))

    service.apply(
        cv,
        [
            {"op": "add", "path": "/work_experience/-", "value": new_job},
            {"op": "add", "path": "/work_experience/2/bullet_points/-", "value": "second"},
            {"op": "set", "path": "/work_experience/2/company", "value": "Edited"},
            {"op": "set", "path": "/contact", "value": new_contact},
            {"op": "set", "path": "/contact/email", "value": "b@example.com"},
        ],
    )

    assert (new_job, new_contact) == snapshot


def test_operation_objects_can_be_reused_and_are_not_modified(
    service: CVCorrectionService, cv: CV
) -> None:
    """Operations hold their own value; applying them must not edit that value in place.

    The item added first is not valid yet (no company or title), so the batch keeps working
    on the raw value: the next operation edits it in place, and it must be a private copy.
    """
    add_job = AddOperation(
        op="add",
        path="/work_experience/-",
        value={"company": None, "job_title": None, "location": "Ankara"},
    )
    set_company = SetOperation(op="set", path="/work_experience/2/company", value="New Co")
    add_bullet = AddOperation(op="add", path="/work_experience/2/bullet_points/-", value="second")
    batch: list[AddOperation | SetOperation] = [add_job, set_company, add_bullet]

    first = service.apply(cv, batch).cv
    second = service.apply(cv, batch).cv

    assert first == second
    assert first.work_experience[2].company == "New Co"
    assert first.work_experience[2].bullet_points == ["second"]
    assert add_job.value == {"company": None, "job_title": None, "location": "Ankara"}


def test_set_operation_objects_are_not_modified_either(
    service: CVCorrectionService, cv: CV
) -> None:
    replace_job = SetOperation(
        op="set",
        path="/work_experience/0",
        value={"company": None, "job_title": None, "location": "Ankara"},  # not valid yet
    )
    rename = SetOperation(op="set", path="/work_experience/0/company", value="Renamed")
    batch: list[SetOperation] = [replace_job, rename]

    first = service.apply(cv, batch).cv
    second = service.apply(cv, batch).cv

    assert first == second
    assert first.work_experience[0].company == "Renamed"
    assert replace_job.value == {"company": None, "job_title": None, "location": "Ankara"}


def test_the_result_shares_no_objects_with_the_original(
    service: CVCorrectionService, cv: CV
) -> None:
    before = cv.model_dump()

    outcome = service.apply(cv, [{"op": "set", "path": "/summary", "value": "x"}])
    outcome.cv.work_experience[0].bullet_points.append("added later")
    outcome.cv.skills.technical_skills.clear()
    outcome.cv.contact.full_name = "Changed afterwards"

    assert outcome.cv.work_experience[0] is not cv.work_experience[0]
    assert cv.model_dump() == before


def test_an_empty_batch_returns_an_equal_but_separate_copy(
    service: CVCorrectionService, cv: CV
) -> None:
    outcome = service.apply(cv, [])

    assert outcome.cv == cv and outcome.cv is not cv
    assert outcome.changes == []


def test_values_in_the_payload_are_copied_not_shared(service: CVCorrectionService, cv: CV) -> None:
    project = {"name": "Side project", "technologies": ["Python"]}

    outcome = service.apply(cv, [{"op": "add", "path": "/projects/-", "value": project}])
    project["name"] = "Changed after the call"
    project["technologies"].append("Rust")  # type: ignore[attr-defined]

    assert outcome.cv.projects[0].name == "Side project"
    assert outcome.cv.projects[0].technologies == ["Python"]
    assert outcome.changes[0].new_value == {"name": "Side project", "technologies": ["Python"]}


# === change log ====================================================================


def test_each_operation_type_is_logged_with_old_and_new_value(
    service: CVCorrectionService, skills_cv: CV
) -> None:
    outcome = service.apply(
        skills_cv,
        [
            {"op": "set", "path": "/skills/technical_skills/0", "value": "A2"},
            {"op": "add", "path": "/skills/technical_skills/-", "value": "E"},
            {"op": "remove", "path": "/skills/technical_skills/1"},
            {
                "op": "move",
                "from": "/skills/technical_skills/3",
                "path": "/skills/technical_skills/0",
            },
        ],
    )

    set_entry, add_entry, remove_entry, move_entry = outcome.changes
    assert (set_entry.operation, set_entry.path) == ("set", "/skills/technical_skills/0")
    assert (set_entry.old_value, set_entry.new_value, set_entry.from_path) == ("A", "A2", None)
    assert (add_entry.operation, add_entry.path) == ("add", "/skills/technical_skills/4")
    assert (add_entry.old_value, add_entry.new_value) == (None, "E")  # "-" became index 4
    assert (remove_entry.operation, remove_entry.path) == ("remove", "/skills/technical_skills/1")
    assert (remove_entry.old_value, remove_entry.new_value) == ("B", None)
    assert (move_entry.operation, move_entry.from_path) == ("move", "/skills/technical_skills/3")
    assert move_entry.path == "/skills/technical_skills/0"
    assert (move_entry.old_value, move_entry.new_value) == ("E", "E")


def test_the_change_log_follows_the_order_of_the_operations(
    service: CVCorrectionService, cv: CV
) -> None:
    outcome = service.apply(
        cv,
        [
            {"op": "set", "path": "/summary", "value": "one"},
            {"op": "set", "path": "/summary", "value": "two"},
        ],
    )

    assert [(e.old_value, e.new_value) for e in outcome.changes] == [
        ("Ödeme sistemlerinde altı yıllık deneyime sahip backend mühendisi.", "one"),
        ("one", "two"),
    ]


def test_every_entry_carries_the_timestamp_of_the_batch(
    service: CVCorrectionService, cv: CV
) -> None:
    outcome = service.apply(
        cv,
        [
            {"op": "set", "path": "/summary", "value": "a"},
            {"op": "set", "path": "/summary", "value": "b"},
        ],
    )

    assert [entry.timestamp for entry in outcome.changes] == [FIXED_TIME, FIXED_TIME]


def test_the_default_clock_gives_timezone_aware_utc_times(cv: CV) -> None:
    before = datetime.now(timezone.utc)

    outcome = CVCorrectionService().apply(cv, [{"op": "set", "path": "/summary", "value": "a"}])

    stamp = outcome.changes[0].timestamp
    assert stamp.tzinfo is not None and stamp.utcoffset() == timedelta(0)
    assert before <= stamp <= datetime.now(timezone.utc)


def test_old_value_is_what_the_cv_stored_and_new_value_is_what_was_submitted(
    service: CVCorrectionService, cv: CV
) -> None:
    outcome = service.apply(
        cv, [{"op": "set", "path": "/work_experience/0/end_date", "value": "Mar 2024"}]
    )

    assert outcome.changes[0].old_value == "Present"  # as stored (normalized from "Devam ediyor")
    assert outcome.changes[0].new_value == "Mar 2024"  # as submitted ...
    assert outcome.cv.work_experience[0].end_date == "2024-03"  # ... the CV stores the normal form


def test_removed_and_moved_items_are_logged_in_full(service: CVCorrectionService, cv: CV) -> None:
    outcome = service.apply(
        cv,
        [
            {"op": "remove", "path": "/work_experience/1"},
            {"op": "move", "from": "/education/0", "path": "/education/0"},
        ],
    )

    removed, moved = outcome.changes
    assert removed.old_value == cv.work_experience[1].model_dump()
    assert moved.old_value == moved.new_value == cv.education[0].model_dump()


def test_change_log_values_are_independent_copies(service: CVCorrectionService, cv: CV) -> None:
    before = cv.model_dump()
    outcome = service.apply(cv, [{"op": "remove", "path": "/work_experience/0"}])

    removed = outcome.changes[0].old_value
    assert isinstance(removed, dict)
    removed["company"] = "tampered"  # the log is a plain data structure the caller may edit

    assert cv.model_dump() == before
    assert outcome.cv.work_experience[0].company == "Deneme Yazılım Ltd."


def test_earlier_log_entries_are_not_changed_by_later_operations(
    service: CVCorrectionService, cv: CV
) -> None:
    outcome = service.apply(
        cv,
        [
            {"op": "move", "from": "/work_experience/1", "path": "/work_experience/0"},
            {"op": "set", "path": "/work_experience/0/company", "value": "Renamed afterwards"},
            {"op": "add", "path": "/projects/-", "value": {"name": "Side project"}},
            {"op": "set", "path": "/projects/0/name", "value": "Renamed project"},
        ],
    )

    move_entry, _, add_entry, _ = outcome.changes
    assert isinstance(move_entry.new_value, dict) and isinstance(move_entry.old_value, dict)
    assert move_entry.new_value["company"] == "Deneme Yazılım Ltd."  # as it was when moved
    assert move_entry.old_value["company"] == "Deneme Yazılım Ltd."
    assert isinstance(add_entry.new_value, dict)
    assert add_entry.new_value["name"] == "Side project"  # as it was when added
    assert outcome.cv.work_experience[0].company == "Renamed afterwards"


@pytest.mark.parametrize("operation", ["set", "add"])
def test_log_values_do_not_follow_later_changes_to_the_payload(
    service: CVCorrectionService, cv: CV, operation: str
) -> None:
    value = {"name": "Original name", "technologies": ["Python"]}
    path = "/projects/-" if operation == "add" else "/contact"
    value = value if operation == "add" else {"full_name": "Original name"}

    outcome = service.apply(cv, [{"op": operation, "path": path, "value": value}])
    value[next(iter(value))] = "Changed after the call"

    entry_value = outcome.changes[0].new_value
    assert isinstance(entry_value, dict)
    assert "Changed after the call" not in entry_value.values()


def test_the_change_log_can_be_serialized_for_an_api_response(
    service: CVCorrectionService, cv: CV
) -> None:
    outcome = service.apply(cv, [{"op": "set", "path": "/summary", "value": "x"}])

    assert '"operation":"set"' in outcome.model_dump_json()
    assert type(outcome).model_validate_json(outcome.model_dump_json()) == outcome


# === operation input ===============================================================


def test_operations_can_be_given_as_models_or_dicts(
    service: CVCorrectionService, skills_cv: CV
) -> None:
    outcome = service.apply(
        skills_cv,
        [
            SetOperation(op="set", path="/skills/technical_skills/0", value="A2"),
            {"op": "add", "path": "/skills/technical_skills/-", "value": "E"},
            AddOperation(op="add", path="/skills/technical_skills/-", value="F"),
            MoveOperation(
                op="move", from_path="/skills/technical_skills/0", path="/skills/technical_skills/-"
            ),
        ],
    )

    assert skills_of(outcome.cv) == ["B", "C", "D", "E", "F", "A2"]


@pytest.mark.parametrize(
    "bad",
    [
        {"op": "replace", "path": "/summary", "value": "x"},
        {"op": "set", "path": "/summary"},
        {"op": "set", "value": "x"},
        {"op": "set", "path": "/summary", "value": "x", "extra": 1},
        {"op": "remove", "path": "/education/0", "value": 1},
        {"op": "move", "path": "/education/0"},
        {},
        "set /summary",
        42,
        None,
        ["set", "/summary"],
    ],
)
def test_malformed_operations_are_rejected_before_anything_is_applied(
    service: CVCorrectionService, cv: CV, bad: Any
) -> None:
    before = cv.model_dump()

    with pytest.raises(CVCorrectionError) as info:
        service.apply(cv, [{"op": "set", "path": "/summary", "value": "fine"}, bad])

    assert info.value.code == "cv_correction_invalid_operation"
    assert info.value.operation_index == 1
    assert cv.model_dump() == before


def test_unknown_operation_names_are_reported(service: CVCorrectionService, cv: CV) -> None:
    error = failure(service, cv, {"op": "replace", "path": "/summary", "value": "x"})

    assert "malformed" in error.message
    assert "set" in error.message and "move" in error.message  # lists the valid operations


def test_a_batch_may_not_exceed_the_configured_size(cv: CV) -> None:
    small = CVCorrectionService(max_operations=3)
    batch = [{"op": "set", "path": "/summary", "value": str(n)} for n in range(4)]

    assert small.apply(cv, batch[:3]).cv.summary == "2"
    with pytest.raises(CVCorrectionError) as info:
        small.apply(cv, batch)

    assert info.value.code == "cv_correction_too_many_operations"
    assert "at most 3" in info.value.message


# === privacy =======================================================================


def test_submitted_values_never_reach_the_logs(
    service: CVCorrectionService, cv: CV, caplog: pytest.LogCaptureFixture, log_stream: Any
) -> None:
    with caplog.at_level(logging.DEBUG):
        service.apply(
            cv,
            [
                {"op": "set", "path": "/summary", "value": SECRET},
                {"op": "add", "path": "/skills/technical_skills/-", "value": f"{SECRET}-skill"},
                {"op": "remove", "path": "/work_experience/0/bullet_points/0"},
                {"op": "move", "from": "/work_experience/1", "path": "/work_experience/0"},
            ],
        )
        with pytest.raises(CVCorrectionError):
            service.apply(cv, [{"op": "set", "path": "/contact/email", "value": {"v": SECRET}}])
        with pytest.raises(CVCorrectionError):
            service.apply(
                cv,
                [
                    {"op": "remove", "path": "/work_experience/9"},
                    {"op": "set", "path": "/x", "value": SECRET},
                ],
            )

    output = log_stream.getvalue() + caplog.text
    assert "cv_corrected operations=4 set=1 add=1 remove=1 move=1" in output
    for private in (SECRET, "ayse.yilmaz", "Örnek Teknoloji", "Ayşe", "mentorluk"):
        assert private not in output


# === architecture: deterministic, no LLM, no storage ===============================


SERVICE_FILES = [
    ROOT / "app" / "services" / "cv" / "corrections.py",
    ROOT / "app" / "services" / "cv" / "paths.py",
]
FORBIDDEN_IMPORTS = {
    "openai",
    "tenacity",
    "pdfplumber",
    "pdfminer",
    "httpx",
    "httpx2",
    "requests",
    "sqlite3",
    "sqlalchemy",
    "pickle",
    "shelve",
    "tempfile",
    "pathlib",
}
FORBIDDEN_APP_MODULES = ("app.core.llm", "app.services.llm", "app.services.pdf", "app.core.pdf")


@pytest.mark.parametrize("path", SERVICE_FILES, ids=lambda p: p.name)
def test_correction_code_makes_no_llm_calls_and_stores_nothing(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            imported.add(node.module)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id != "open", f"{path.name} must not open files"

    assert not {name.split(".")[0] for name in imported} & FORBIDDEN_IMPORTS
    assert not [name for name in imported if name.startswith(FORBIDDEN_APP_MODULES)]


def test_service_satisfies_the_corrector_protocol(service: CVCorrectionService) -> None:
    assert isinstance(service, CVCorrector)


# === realistic corrections =========================================================


def test_a_typical_round_of_corrections_in_one_batch(service: CVCorrectionService, cv: CV) -> None:
    outcome = service.apply(
        cv,
        [
            {"op": "set", "path": "/work_experience/1/company", "value": "Deneme Yazılım A.Ş."},
            # a bullet that the parser attached to the wrong job
            {
                "op": "move",
                "from": "/work_experience/0/bullet_points/2",
                "path": "/work_experience/1/bullet_points/-",
            },
            # a skill that is not really in the CV, and one that was missed
            {"op": "remove", "path": "/skills/technical_skills/3"},
            {"op": "add", "path": "/skills/technical_skills/-", "value": "Redis"},
            {"op": "set", "path": "/contact/phone", "value": None},
            # oldest job first
            {"op": "move", "from": "/work_experience/1", "path": "/work_experience/0"},
        ],
    )

    corrected = outcome.cv
    assert [job.company for job in corrected.work_experience] == [
        "Deneme Yazılım A.Ş.",
        "Örnek Teknoloji A.Ş.",
    ]
    assert (
        corrected.work_experience[0].bullet_points[-1]
        == "Beş kişilik ekibe teknik mentorluk yaptı."
    )
    assert len(corrected.work_experience[1].bullet_points) == 2
    assert skills_of(corrected) == ["Python", "FastAPI", "PostgreSQL", "Redis"]
    assert corrected.contact.phone is None
    assert corrected.education == cv.education and corrected.languages == cv.languages
    assert len(outcome.changes) == 6


@pytest.mark.anyio
async def test_corrections_work_on_the_output_of_the_cv_parser(
    service: CVCorrectionService,
) -> None:
    parser = LLMCVParser(
        FakeLLMProvider(extraction_answer(mixed_language_cv_payload())),
        max_retries=1,
        min_chars=10,
        max_chars=10_000,
    )
    parsed = await parser.parse("some CV text that is long enough")

    outcome = service.apply(
        parsed, [{"op": "set", "path": "/contact/full_name", "value": "Ayşe Y."}]
    )

    assert outcome.cv.contact.full_name == "Ayşe Y."
    assert parsed.contact.full_name == "Ayşe Yılmaz"


def test_factory_builds_a_corrector_with_the_configured_batch_limit(
    settings: Settings, cv: CV
) -> None:
    corrector = build_cv_correction_service(
        settings.model_copy(update={"max_correction_operations": 2})
    )
    batch = [{"op": "set", "path": "/summary", "value": str(n)} for n in range(3)]

    assert isinstance(corrector, CVCorrector)
    assert corrector.apply(cv, batch[:2]).cv.summary == "1"
    with pytest.raises(CVCorrectionError) as info:
        corrector.apply(cv, batch)
    assert info.value.code == "cv_correction_too_many_operations"


def test_the_example_batch_in_the_readme_really_works(service: CVCorrectionService) -> None:
    """The documented example must stay executable: documentation that lies is worse than none."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    block = readme.split("**A batch is a list of operations**", 1)[1]
    operations = json.loads(block.split("```json", 1)[1].split("```", 1)[0])
    cv = CV.model_validate(
        {
            "contact": {"email": "old@example.com", "phone": "+90 000"},
            "skills": {"technical_skills": ["Python", "SQL", "Git", "Linux"]},
            "work_experience": [
                {"company": "First Co", "bullet_points": ["a1", "a2", "a3"]},
                {"company": "Second Co", "bullet_points": ["b1", "b2", "b3"]},
            ],
        }
    )

    outcome = service.apply(cv, operations)

    assert [change.operation for change in outcome.changes] == [op["op"] for op in operations]
    assert outcome.cv.contact.email == "ayse@example.com" and outcome.cv.contact.phone is None
    assert outcome.cv.skills.technical_skills[-1] == "Docker"
    assert [job.company for job in outcome.cv.work_experience] == ["Second Co", "First Co"]
