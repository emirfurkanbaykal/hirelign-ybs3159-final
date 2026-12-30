"""Which test files belong to the files that changed: ``pytest --changed``.

While working on a card the useful run is the tests of the files that were touched, not the whole
suite (the full run stays the gate before a push). The rule is plain text matching, so it can be
read and trusted:

* a changed test file is run;
* a changed module (``app/services/match/analyzer.py``) runs every test file that names it
  (``app.services.match.analyzer``) or imports from its package
  (``from app.services.match import``), because a package re-exports its modules;
* a changed test helper (``tests/match_helpers.py``) runs every test file that imports it;
* a changed file that is not Python (a template, a data file) runs every test file that names it;
* a change to ``tests/conftest.py``, ``pyproject.toml`` or a ``requirements`` file runs everything;
* a changed ``README.md`` or other text runs nothing.

It looks one step far: a module that only another module uses is found through that module's own
tests only if those tests name it. That is why this is the fast check of a card and not the gate.
"""

import re
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

EVERYTHING = frozenset({"tests/conftest.py", "pyproject.toml"})
SOURCE_FOLDERS = ("app/", "frontend/", "scripts/", "migrations/", "tests/")
TEXT_ONLY = (".md", ".txt", ".ini", ".cfg", ".toml", ".yml", ".yaml", ".gitignore", ".env.example")


@dataclass(frozen=True)
class Selection:
    """The test files to run, or all of them."""

    files: frozenset[str]
    everything: bool = False


def module_name(path: str) -> str | None:
    """``app/services/match/analyzer.py`` -> ``app.services.match.analyzer`` (None: not Python)."""
    pure = PurePosixPath(path)
    if pure.suffix != ".py":
        return None
    parts = list(pure.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts) if parts else None


def _names(module: str, text: str) -> bool:
    """Does the text name the module, or import from the package it lives in?"""
    if re.search(rf"(?<![\w.]){re.escape(module)}(?!\w)", text):
        return True
    parent = module.rpartition(".")[0]
    # A package re-exports its modules (``from app.services.match import MatchAnalyzer``): a test
    # that imports from the package may be running the changed module.
    return bool(parent) and bool(re.search(rf"(?m)^\s*from {re.escape(parent)} import\b", text))


def select(changed: Iterable[str], tests: dict[str, str]) -> Selection:
    """The test files for the changed files.

    ``changed`` are paths from the project folder with ``/``; ``tests`` maps each test file (a
    ``tests/...py`` path) to its text.
    """
    chosen: set[str] = set()
    for path in changed:
        pure = PurePosixPath(path).as_posix()
        if pure in EVERYTHING or PurePosixPath(pure).name.startswith("requirements"):
            return Selection(frozenset(tests), everything=True)
        name = PurePosixPath(pure).name
        if pure.startswith("tests/") and name.startswith("test_") and pure in tests:
            chosen.add(pure)
            continue
        module = module_name(pure)
        if module is not None and pure.startswith(SOURCE_FOLDERS):
            chosen.update(file for file, text in tests.items() if _names(module, text))
        elif module is None and not pure.endswith(TEXT_ONLY):
            chosen.update(file for file, text in tests.items() if name in text)
    return Selection(frozenset(chosen))


def read_tests(root: Path) -> dict[str, str]:
    """Every ``test_*.py`` file under ``tests/``, by its path from ``root``."""
    texts: dict[str, str] = {}
    for file in sorted((root / "tests").rglob("test_*.py")):
        texts[file.relative_to(root).as_posix()] = file.read_text(encoding="utf-8")
    return texts


def changed_paths(root: Path) -> list[str]:
    """The files git reports as changed or new in ``root`` (committed work is not included).

    Raises:
        RuntimeError: When git is missing or ``root`` is not a git folder.
    """
    try:
        done = subprocess.run(
            ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
            cwd=root,
            capture_output=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError(f"--changed needs git in {root}: {type(error).__name__}") from None
    entries = done.stdout.decode("utf-8", "replace").split("\0")
    paths: list[str] = []
    skip_next = False
    for entry in entries:
        if skip_next:  # the old name of a renamed file
            skip_next = False
            continue
        if len(entry) < 4:
            continue
        if entry[0] in "RC" or entry[1] in "RC":
            skip_next = True
        paths.append(entry[3:])
    return paths
