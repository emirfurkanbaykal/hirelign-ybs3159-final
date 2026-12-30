"""Applies the user's corrections to a parsed CV: deterministic, in memory, no LLM.

How a batch is applied
----------------------
1. Every operation is parsed and checked for syntax first; a malformed one stops everything.
2. The CV is dumped into plain dicts and lists (a deep copy, so the original object is
   never touched) and the operations run on that copy, in order.
3. After each operation the copy is validated with the CV schema; if it is valid it is
   replaced by the validated, fully expanded form. This is what lets a later operation of the
   same batch address a field that an earlier one only implied (add a job with just a
   company, then add bullet points to it). A copy that is not valid at that moment simply
   continues as it is: a batch may pass through a temporarily incomplete state (clear a
   company, then set the job title).
4. Only the *final* state must be a valid CV. If it is not, or if any operation fails,
   :class:`~app.core.cv.CVCorrectionError` is raised and the copy is thrown away: a batch is
   applied completely or not at all.

The user's corrections are the source of truth: no rule other than the CV schema is applied
to them. Privacy: submitted values are never logged or put into error messages; the log line
only counts operations. The change log goes to the caller.
"""

import copy
import logging
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from pydantic import TypeAdapter, ValidationError

from app.core.cv import CVCorrectionError
from app.core.cv.errors import (
    CORRECTION_INDEX_OUT_OF_RANGE,
    CORRECTION_INVALID_OPERATION,
    CORRECTION_INVALID_PATH,
    CORRECTION_INVALID_VALUE,
    CORRECTION_TOO_MANY_OPERATIONS,
)
from app.schemas.cv import CV
from app.schemas.cv_corrections import (
    AddOperation,
    ChangeLogEntry,
    CorrectionOperation,
    CorrectionResult,
    MoveOperation,
    OperationName,
    RemoveOperation,
    SetOperation,
)
from app.services.cv.paths import (
    END_OF_LIST,
    PathSyntaxError,
    format_pointer,
    parse_index,
    parse_pointer,
)

logger = logging.getLogger(__name__)

DEFAULT_MAX_OPERATIONS = 100

_OPERATION_TYPES = (SetOperation, AddOperation, RemoveOperation, MoveOperation)
_OPERATION_ADAPTER: TypeAdapter[CorrectionOperation] = TypeAdapter(CorrectionOperation)


class _Failure(Exception):
    """An operation cannot be carried out (internal; becomes a ``CVCorrectionError``)."""

    def __init__(self, code: str, path: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.path = path
        self.reason = reason


@dataclass(frozen=True, slots=True)
class _Draft:
    """What one operation did, before the timestamp is added.

    The values may still be objects that later operations edit; they become safe snapshots
    when the :class:`ChangeLogEntry` is created straight afterwards (validation copies them).
    """

    operation: OperationName
    path: str
    from_path: str | None
    old_value: Any
    new_value: Any


# --- walking the data ---------------------------------------------------------------


def _tokens(pointer: str) -> list[str]:
    try:
        return parse_pointer(pointer)
    except PathSyntaxError as error:
        raise _Failure(CORRECTION_INVALID_OPERATION, pointer[:200], str(error)) from None


def _step(container: Any, segment: str, walked: list[str]) -> Any:
    """Go one level down. ``walked`` are the segments up to and including ``segment``."""
    where = format_pointer(walked)
    if isinstance(container, dict):
        if segment not in container:
            raise _Failure(CORRECTION_INVALID_PATH, where, f"there is no field '{segment}'")
        return container[segment]
    if isinstance(container, list):
        index = parse_index(segment)
        if index is None:
            raise _Failure(CORRECTION_INVALID_PATH, where, "a list index must be a whole number")
        if index >= len(container):
            raise _Failure(
                CORRECTION_INDEX_OUT_OF_RANGE,
                where,
                f"index {index} is out of range (the list has {len(container)} items)",
            )
        return container[index]
    raise _Failure(
        CORRECTION_INVALID_PATH,
        format_pointer(walked[:-1]),
        "this value has no fields or items to go into",
    )


def _parent_and_last(data: Any, tokens: list[str]) -> tuple[Any, str]:
    """The container that holds the target, and the target's own segment."""
    node = data
    for position, segment in enumerate(tokens[:-1]):
        node = _step(node, segment, tokens[: position + 1])
    return node, tokens[-1]


def _existing_index(items: list[Any], segment: str, tokens: list[str]) -> int:
    """Index of an item that must exist."""
    index = parse_index(segment)
    where = format_pointer(tokens)
    if index is None:
        raise _Failure(CORRECTION_INVALID_PATH, where, "a list index must be a whole number")
    if index >= len(items):
        raise _Failure(
            CORRECTION_INDEX_OUT_OF_RANGE,
            where,
            f"index {index} is out of range (the list has {len(items)} items)",
        )
    return index


def _insertion_index(items: list[Any], segment: str, tokens: list[str]) -> int:
    """Index at which an item may be inserted: 0 to the length, or ``-`` for the end."""
    if segment == END_OF_LIST:
        return len(items)
    index = parse_index(segment)
    where = format_pointer(tokens)
    if index is None:
        raise _Failure(
            CORRECTION_INVALID_PATH, where, "a list index must be a whole number or '-' (the end)"
        )
    if index > len(items):
        raise _Failure(
            CORRECTION_INDEX_OUT_OF_RANGE,
            where,
            f"index {index} is out of range (a list with {len(items)} items accepts 0 to "
            f"{len(items)}, or '-')",
        )
    return index


def _require_list(parent: Any, tokens: list[str], hint: str) -> list[Any]:
    if not isinstance(parent, list):
        raise _Failure(CORRECTION_INVALID_PATH, format_pointer(tokens), hint)
    return parent


# --- the four operations ------------------------------------------------------------


def _apply_set(data: Any, op: SetOperation) -> _Draft:
    tokens = _tokens(op.path)
    parent, last = _parent_and_last(data, tokens)
    new_value = copy.deepcopy(op.value)
    if isinstance(parent, dict):
        if last not in parent:
            raise _Failure(
                CORRECTION_INVALID_PATH, format_pointer(tokens), f"there is no field '{last}'"
            )
        old_value = parent[last]
        parent[last] = new_value
    elif isinstance(parent, list):
        index = _existing_index(parent, last, tokens)
        old_value = parent[index]
        parent[index] = new_value
    else:
        raise _Failure(
            CORRECTION_INVALID_PATH,
            format_pointer(tokens[:-1]),
            "this value has no fields or items to go into",
        )
    return _Draft("set", format_pointer(tokens), None, old_value, new_value)


def _apply_add(data: Any, op: AddOperation) -> _Draft:
    tokens = _tokens(op.path)
    parent, last = _parent_and_last(data, tokens)
    items = _require_list(parent, tokens, "'add' inserts into a list; use 'set' to change a field")
    index = _insertion_index(items, last, tokens)
    inserted = copy.deepcopy(op.value)  # later operations edit this item, never the caller's
    items.insert(index, inserted)
    return _Draft("add", format_pointer([*tokens[:-1], index]), None, None, inserted)


def _apply_remove(data: Any, op: RemoveOperation) -> _Draft:
    tokens = _tokens(op.path)
    parent, last = _parent_and_last(data, tokens)
    items = _require_list(
        parent, tokens, "'remove' deletes list items; use 'set' with null to clear a field"
    )
    index = _existing_index(items, last, tokens)
    removed = items.pop(index)
    return _Draft("remove", format_pointer([*tokens[:-1], index]), None, removed, None)


def _apply_move(data: Any, op: MoveOperation) -> _Draft:
    source = _tokens(op.from_path)
    target = _tokens(op.path)
    if len(target) > len(source) and target[: len(source)] == source:
        raise _Failure(
            CORRECTION_INVALID_PATH, op.path[:200], "an item cannot be moved into itself"
        )

    source_parent, source_last = _parent_and_last(data, source)
    source_items = _require_list(
        source_parent, source, "'move' moves list items; the source is not a list item"
    )
    source_index = _existing_index(source_items, source_last, source)
    item = source_items.pop(source_index)

    # The target is read against the data *after* the item was taken out.
    target_parent, target_last = _parent_and_last(data, target)
    target_items = _require_list(
        target_parent, target, "'move' puts the item into a list; the target is not a list item"
    )
    target_index = _insertion_index(target_items, target_last, target)
    target_items.insert(target_index, item)
    return _Draft(
        "move",
        format_pointer([*target[:-1], target_index]),
        format_pointer([*source[:-1], source_index]),
        item,
        item,
    )


_HANDLERS: dict[str, Callable[[Any, Any], _Draft]] = {
    "set": _apply_set,
    "add": _apply_add,
    "remove": _apply_remove,
    "move": _apply_move,
}


# --- the service --------------------------------------------------------------------


def _loc_to_pointer(location: Sequence[str | int]) -> str:
    return format_pointer(location) or "(the CV itself)"


class CVCorrectionService:
    """Applies batches of user corrections to a :class:`~app.schemas.cv.CV`."""

    def __init__(
        self,
        *,
        max_operations: int = DEFAULT_MAX_OPERATIONS,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        """Create the service.

        Args:
            max_operations: Largest accepted batch.
            clock: Returns the current time; replaced in tests. Defaults to UTC now.
        """
        self._max_operations = max_operations
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def apply(
        self, cv: CV, operations: Sequence[CorrectionOperation | Mapping[str, Any]]
    ) -> CorrectionResult:
        """Apply ``operations`` all together or not at all. See :class:`CVCorrector`.

        Operations may be given as parsed models or as plain dicts (for example straight
        from a JSON request body). An empty batch returns an unchanged copy and no changes.

        Raises:
            CVCorrectionError: Too many operations, a malformed operation or path, an
                unknown field, an index out of range, or a final CV that is not valid.
        """
        if len(operations) > self._max_operations:
            raise CVCorrectionError(
                f"A batch may contain at most {self._max_operations} operations "
                f"({len(operations)} were sent).",
                code=CORRECTION_TOO_MANY_OPERATIONS,
            )
        parsed = [self._parse_operation(index, raw) for index, raw in enumerate(operations)]

        working = cv.model_dump()  # plain dicts and lists: a deep copy of the original
        validated: CV | None = None  # the model for the current state, while it is valid
        applied_at = self._clock()
        changes: list[ChangeLogEntry] = []
        for index, operation in enumerate(parsed):
            try:
                draft = _HANDLERS[operation.op](working, operation)
            except _Failure as failure:
                raise CVCorrectionError(
                    f"Operation {index} ({operation.op}) at {failure.path}: {failure.reason}.",
                    code=failure.code,
                    path=failure.path,
                    operation_index=index,
                ) from None
            changes.append(
                ChangeLogEntry(
                    operation=draft.operation,
                    path=draft.path,
                    from_path=draft.from_path,
                    old_value=draft.old_value,
                    new_value=draft.new_value,
                    timestamp=applied_at,
                )
            )
            validated = self._try_validate(working)
            if validated is not None:
                working = validated.model_dump()  # complete form: defaults filled in

        corrected = validated if validated is not None else self._validate(working)
        counts = Counter(operation.op for operation in parsed)
        logger.info(
            "cv_corrected operations=%d set=%d add=%d remove=%d move=%d",
            len(parsed),
            counts["set"],
            counts["add"],
            counts["remove"],
            counts["move"],
        )
        return CorrectionResult(cv=corrected, changes=changes)

    @staticmethod
    def _parse_operation(index: int, raw: object) -> CorrectionOperation:
        if isinstance(raw, _OPERATION_TYPES):
            return raw
        if not isinstance(raw, Mapping):
            raise CVCorrectionError(
                f"Operation {index}: an operation must be an object such as "
                '{"op": "set", "path": "/summary", "value": "..."}.',
                code=CORRECTION_INVALID_OPERATION,
                operation_index=index,
            )
        try:
            return _OPERATION_ADAPTER.validate_python(dict(raw))
        except ValidationError as error:
            problems = "; ".join(
                f"{'.'.join(str(part) for part in item['loc'][1:]) or 'op'}: {item['msg']}"
                for item in error.errors(
                    include_input=False, include_url=False, include_context=False
                )
            )
            raise CVCorrectionError(
                f"Operation {index} is malformed ({problems}).",
                code=CORRECTION_INVALID_OPERATION,
                operation_index=index,
            ) from None

    @staticmethod
    def _try_validate(data: dict[str, Any]) -> CV | None:
        """The CV for ``data``, or ``None`` if it is not valid (yet)."""
        try:
            return CV.model_validate(data)
        except ValidationError:
            return None

    @staticmethod
    def _validate(data: dict[str, Any]) -> CV:
        try:
            return CV.model_validate(data)
        except ValidationError as error:
            issues = tuple(
                (_loc_to_pointer(item["loc"]), str(item["msg"]))
                for item in error.errors(
                    include_input=False, include_url=False, include_context=False
                )
            )
            first_path, first_reason = issues[0]
            more = f" (and {len(issues) - 1} more problem(s))" if len(issues) > 1 else ""
            raise CVCorrectionError(
                f"The corrected CV would not be valid: {first_path}: {first_reason}{more}.",
                code=CORRECTION_INVALID_VALUE,
                path=first_path,
                issues=issues,
            ) from None
