"""Corrections the user makes to a parsed CV, and the record of what changed.

A *batch* is a list of operations in a JSON-Patch-like shape (RFC 6902 style), applied by
:class:`app.services.cv.corrections.CVCorrectionService`::

    [
      {"op": "set",    "path": "/contact/email", "value": "ayse@example.com"},
      {"op": "add",    "path": "/skills/technical_skills/-", "value": "Docker"},
      {"op": "remove", "path": "/work_experience/1/bullet_points/2"},
      {"op": "move",   "from": "/work_experience/1", "path": "/work_experience/0"}
    ]

Paths are JSON Pointers (RFC 6901) into the CV: field names and list indexes separated by
``/`` (``/work_experience/0/bullet_points/1``). The path of the whole CV (``""``) is not allowed.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from app.schemas.cv import CV

OperationName = Literal["set", "add", "remove", "move"]


class _Operation(BaseModel):
    """Base of all operations: unknown keys (typos such as ``paht``) are rejected."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class SetOperation(_Operation):
    """Replace the value at ``path`` (a field or an existing list item) with ``value``.

    ``value`` replaces the whole target: setting an object or a list gives it exactly the
    given content. ``null`` clears an optional field.
    """

    op: Literal["set"]
    path: str
    value: JsonValue


class AddOperation(_Operation):
    """Insert ``value`` into the list that ``path`` points into.

    The last path segment is the insertion index (``0`` to the current length), or ``-`` to
    append at the end. Existing items from that index on move one position down.
    """

    op: Literal["add"]
    path: str
    value: JsonValue


class RemoveOperation(_Operation):
    """Remove the list item at ``path``. Items after it move one position up."""

    op: Literal["remove"]
    path: str


class MoveOperation(_Operation):
    """Move the list item at ``from`` to ``path``, which may be in another list.

    The item is removed first; ``path`` is then read against the list *without* it (like
    ``add``: an index from ``0`` to the remaining length, or ``-`` for the end). Within one
    list this reorders items; across lists it moves, for example, a bullet point to another job.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    op: Literal["move"]
    from_path: str = Field(alias="from")
    path: str


CorrectionOperation = Annotated[
    SetOperation | AddOperation | RemoveOperation | MoveOperation,
    Field(discriminator="op"),
]


class ChangeLogEntry(BaseModel):
    """What one applied operation changed.

    Attributes:
        operation: ``set``, ``add``, ``remove`` or ``move``.
        path: Where the change happened. For ``add`` and ``move`` the index is the real one
            (a ``-`` in the request is replaced by the position it resolved to).
        from_path: Only for ``move``: where the item came from.
        old_value: The value that was there before (``None`` for ``add``). For ``move``
            the moved item.
        new_value: The value now (``None`` for ``remove``). For ``move`` the moved item.
            It is the value as submitted: the CV may store a normalized form of it
            (for example the date ``Jan 2020`` becomes ``2020-01``).
        timestamp: When the batch was applied (UTC); all entries of a batch share it.
    """

    model_config = ConfigDict(frozen=True)

    operation: OperationName
    path: str
    from_path: str | None = None
    old_value: JsonValue
    new_value: JsonValue
    timestamp: datetime


class CorrectionResult(BaseModel):
    """The outcome of a successful batch: the corrected CV and what changed.

    Attributes:
        cv: A new, schema-valid CV. The CV that was passed in is untouched.
        changes: One entry per operation, in the order they were applied.
    """

    model_config = ConfigDict(frozen=True)

    cv: CV
    changes: list[ChangeLogEntry]
