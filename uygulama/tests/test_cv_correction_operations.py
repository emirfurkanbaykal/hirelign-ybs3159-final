"""Tests for the correction payload schema (JSON-Patch-like operations) and the result types."""

from datetime import datetime, timezone
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from app.schemas.cv import CV
from app.schemas.cv_corrections import (
    AddOperation,
    ChangeLogEntry,
    CorrectionOperation,
    CorrectionResult,
    MoveOperation,
    RemoveOperation,
    SetOperation,
)

ADAPTER: TypeAdapter[CorrectionOperation] = TypeAdapter(CorrectionOperation)


@pytest.mark.parametrize(
    ("payload", "expected_type"),
    [
        ({"op": "set", "path": "/summary", "value": "text"}, SetOperation),
        ({"op": "add", "path": "/skills/technical_skills/-", "value": "Docker"}, AddOperation),
        ({"op": "remove", "path": "/education/0"}, RemoveOperation),
        ({"op": "move", "from": "/education/1", "path": "/education/0"}, MoveOperation),
    ],
)
def test_each_operation_is_parsed_into_its_model(
    payload: dict[str, Any], expected_type: type
) -> None:
    operation = ADAPTER.validate_python(payload)

    assert type(operation) is expected_type
    assert operation.path == payload["path"]


def test_move_uses_from_in_json_and_from_path_in_python() -> None:
    from_json = ADAPTER.validate_python({"op": "move", "from": "/a/1", "path": "/a/0"})
    from_python = MoveOperation(op="move", from_path="/a/1", path="/a/0")

    assert isinstance(from_json, MoveOperation)
    assert from_json.from_path == "/a/1"
    assert from_json == from_python


@pytest.mark.parametrize(
    "value", [None, "text", 3, 2.5, True, [], ["a", 1], {"a": {"b": [1, None]}}]
)
def test_set_and_add_accept_any_json_value_including_null(value: Any) -> None:
    for op in ("set", "add"):
        operation = ADAPTER.validate_python({"op": op, "path": "/x", "value": value})

        assert operation.value == value  # type: ignore[union-attr]


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"op": "set", "path": "/x"},  # a value is required, even if it is null
        {"op": "add", "path": "/x"},
        {"op": "set", "value": "x"},  # no path
        {"op": "remove"},
        {"op": "move", "path": "/a/0"},  # no from
        {"op": "move", "from": "/a/1"},  # no path
        {"op": "replace", "path": "/x", "value": 1},  # not one of set/add/remove/move
        {"op": "SET", "path": "/x", "value": 1},
        {"op": "set", "path": 5, "value": 1},
        {"op": "remove", "path": None},
        {"op": "set", "path": "/x", "value": 1, "paht": "/typo"},
        {"op": "remove", "path": "/x", "value": 1},
        {"op": "set", "path": "/x", "value": {1, 2}},  # not JSON
        {"op": "set", "path": "/x", "value": object()},
    ],
)
def test_malformed_operations_are_rejected(payload: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ADAPTER.validate_python(payload)


def test_operations_are_immutable() -> None:
    operation = SetOperation(op="set", path="/summary", value="x")

    with pytest.raises(ValidationError):
        operation.path = "/other"  # type: ignore[misc]


def test_change_log_entry_is_serializable_and_immutable() -> None:
    entry = ChangeLogEntry(
        operation="move",
        path="/a/0",
        from_path="/a/1",
        old_value={"k": [1]},
        new_value={"k": [1]},
        timestamp=datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc),
    )

    assert ChangeLogEntry.model_validate_json(entry.model_dump_json()) == entry
    with pytest.raises(ValidationError):
        entry.path = "/b"  # type: ignore[misc]


def test_change_log_entry_requires_old_and_new_value_even_if_null() -> None:
    with pytest.raises(ValidationError):
        ChangeLogEntry.model_validate(
            {"operation": "set", "path": "/a", "timestamp": "2026-10-13T12:00:00Z"}
        )
    entry = ChangeLogEntry(
        operation="remove",
        path="/a/0",
        old_value="x",
        new_value=None,
        timestamp=datetime(2026, 10, 13, tzinfo=timezone.utc),
    )
    assert entry.from_path is None


def test_unknown_operation_names_cannot_be_logged() -> None:
    with pytest.raises(ValidationError):
        ChangeLogEntry.model_validate(
            {
                "operation": "replace",
                "path": "/a",
                "old_value": 1,
                "new_value": 2,
                "timestamp": "2026-10-13T12:00:00Z",
            }
        )


def test_correction_result_holds_a_cv_and_the_change_log() -> None:
    result = CorrectionResult(cv=CV(), changes=[])

    assert isinstance(result.cv, CV)
    assert result.changes == []
    with pytest.raises(ValidationError):
        result.changes = []  # type: ignore[misc]
