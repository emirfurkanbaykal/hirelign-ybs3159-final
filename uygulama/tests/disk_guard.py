"""Proof that nothing is written to the disk: the interpreter reports every file it opens.

``sys.addaudithook`` sees each ``open`` of the program (``open()``, ``os.open``, and so every
``tempfile`` function and the roll-over of a ``SpooledTemporaryFile``), whoever makes it: our code,
the framework, a library. While :func:`forbid_disk_writes` is active, an ``open`` for writing is
recorded and *refused*, and the block fails when it ends if there was one.

What it cannot see: a C library that opens its own file (SQLite writes its database file that
way). The CV is not in the database, which other tests check by looking at the file itself.
"""

import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


class DiskWriteAttempt(OSError):
    """Something tried to open a file for writing while that was forbidden.

    Deliberately *not* a ``PermissionError`` or a ``FileExistsError``: on Windows ``tempfile``
    treats both as "that name is taken" and retries up to 10,000 times, which looks like a hang.
    """


class _State:
    installed = False
    depth = 0
    attempts: list[str] = []


_state = _State()


def _audit(event: str, args: tuple[Any, ...]) -> None:
    if event != "open" or _state.depth == 0:
        return
    path, mode, flags = args
    if isinstance(path, int) or str(path).endswith(".pyc") or str(path) == os.devnull:
        return  # a descriptor that is already open, compiled code, the bit bucket
    writing = (isinstance(flags, int) and bool(flags & WRITE_FLAGS)) or (
        isinstance(mode, str) and any(letter in mode for letter in "wax+")
    )
    if writing:
        _state.attempts.append(os.fsdecode(path))
        raise DiskWriteAttempt(f"a write to the disk was refused: {os.path.basename(path)!r}")


def install() -> None:
    """Start watching (once: an audit hook cannot be removed)."""
    if not _state.installed:
        sys.addaudithook(_audit)
        _state.installed = True


@contextmanager
def forbid_disk_writes() -> Iterator[list[str]]:
    """Refuse every file write inside the block; fail at its end if any was attempted."""
    install()
    _state.depth += 1
    attempts_before = len(_state.attempts)
    try:
        yield _state.attempts
    finally:
        _state.depth -= 1
    made = _state.attempts[attempts_before:]
    if made:
        raise AssertionError(f"files were opened for writing: {made}")
