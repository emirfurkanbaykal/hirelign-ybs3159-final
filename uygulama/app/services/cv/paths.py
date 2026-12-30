"""JSON Pointer (RFC 6901) helpers for addressing values inside a CV.

Pure functions, no dependency on the CV schema. A pointer such as
``/work_experience/0/bullet_points/1`` is split into the segments
``["work_experience", "0", "bullet_points", "1"]``; ``~1`` stands for ``/`` and ``~0`` for ``~``
inside a segment.
"""

import re
from collections.abc import Iterable

END_OF_LIST = "-"
MAX_POINTER_CHARS = 500
MAX_POINTER_DEPTH = 12

_INDEX = re.compile(r"^(0|[1-9][0-9]*)$")
_BAD_TILDE = re.compile(r"~(?![01])")


class PathSyntaxError(ValueError):
    """The text is not a valid pointer. The message says why (and never echoes the text)."""


def parse_pointer(pointer: str) -> list[str]:
    """Split a JSON Pointer into its segments.

    Raises:
        PathSyntaxError: Not a pointer into the CV: it must start with ``/``, have no empty
            segment, use ``~`` only as ``~0``/``~1``, and stay within length and depth limits.
    """
    if len(pointer) > MAX_POINTER_CHARS:
        raise PathSyntaxError(f"the path is longer than {MAX_POINTER_CHARS} characters")
    if not pointer.startswith("/"):
        raise PathSyntaxError("a path must start with '/' and point inside the CV")
    segments = pointer[1:].split("/")
    if len(segments) > MAX_POINTER_DEPTH:
        raise PathSyntaxError(f"the path has more than {MAX_POINTER_DEPTH} segments")
    parsed: list[str] = []
    for segment in segments:
        if not segment:
            raise PathSyntaxError("a path must not contain empty segments")
        if _BAD_TILDE.search(segment):
            raise PathSyntaxError("'~' must be written as '~0' and '/' inside a name as '~1'")
        parsed.append(segment.replace("~1", "/").replace("~0", "~"))
    return parsed


def format_pointer(segments: Iterable[str | int]) -> str:
    """Build a JSON Pointer from segments (the inverse of :func:`parse_pointer`)."""
    return "".join(f"/{str(part).replace('~', '~0').replace('/', '~1')}" for part in segments)


def parse_index(segment: str) -> int | None:
    """Return the list index written in ``segment``, or ``None`` if it is not one.

    Only plain non-negative integers without leading zeros are indexes (``0``, ``7``,
    ``12``); ``-1``, ``01``, ``1.5`` and ``-`` are not.
    """
    return int(segment) if _INDEX.match(segment) else None
