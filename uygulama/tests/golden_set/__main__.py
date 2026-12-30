"""Command line: check the golden set and, optionally, evaluate an engine against it.

    python -m tests.golden_set                         # check the file and print a summary
    python -m tests.golden_set --matcher pkg.mod:attr  # also evaluate an engine
    python -m tests.golden_set --matcher pkg.mod:attr --case perfect-backend-python-en

``--matcher`` names a :class:`GoldenMatcher` (an object with an async ``match``) or a function
without arguments that returns one. Exit codes: 0 all good, 1 the file has problems or cases
failed, 2 the command line is wrong.
"""

import argparse
import asyncio
import importlib
import sys
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError

from tests.golden_set.checks import dataset_problems
from tests.golden_set.evaluation import GoldenMatcher, evaluate_golden_set, render_report
from tests.golden_set.loader import load_golden_set
from tests.golden_set.schema import GoldenSet


class MatcherLoadError(ValueError):
    """The ``--matcher`` argument does not lead to a usable engine."""


def load_matcher(spec: str) -> GoldenMatcher:
    """Import ``package.module:attribute`` and turn it into an engine.

    Raises:
        MatcherLoadError: If the module or attribute is missing or is not an engine.
    """
    module_name, separator, attribute = spec.partition(":")
    if not separator or not module_name or not attribute:
        raise MatcherLoadError("use the form package.module:attribute")
    try:
        target = getattr(importlib.import_module(module_name), attribute)
    except (ImportError, AttributeError) as error:
        raise MatcherLoadError(f"cannot import {spec!r} ({type(error).__name__})") from error
    matcher = target if hasattr(target, "match") else target() if callable(target) else None
    if matcher is None or not hasattr(matcher, "match"):
        raise MatcherLoadError(f"{spec!r} is neither an engine nor a function returning one")
    return matcher  # type: ignore[no-any-return]


def _summary(golden: GoldenSet) -> list[str]:
    lines = [f"Golden set: {len(golden.cases)} cases", ""]
    for case in golden.cases:
        low, high = case.expected_score_range
        missing = len(case.expected_missing_critical_skills)
        lines.append(
            f"  {case.id:<48} {case.scenario.value:<28} [{low:>3}, {high:>3}] "
            f"{case.expected_status.value:<15} missing: {missing}"
        )
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line. Returns the process exit code."""
    parser = argparse.ArgumentParser(prog="python -m tests.golden_set", description=__doc__)
    parser.add_argument("--path", type=Path, help="golden set file (default: the bundled one)")
    parser.add_argument("--matcher", metavar="MODULE:ATTR", help="engine to evaluate")
    parser.add_argument("--case", action="append", metavar="ID", help="evaluate only this case")
    args = parser.parse_args(argv)

    try:
        golden = load_golden_set(args.path)
    except OSError as error:
        print(f"Cannot read the golden set: {type(error).__name__}")
        return 1
    except ValidationError as error:
        print("The golden set does not match its schema:")
        for item in error.errors():
            location = ".".join(str(part) for part in item["loc"])
            print(f"  {location}: {item['msg']}")
        return 1

    problems = dataset_problems(golden)
    if problems:
        print(f"The golden set has {len(problems)} problem(s):")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    for line in _summary(golden):
        print(line)
    print("\nChecks passed: labels agree with the texts, coverage and privacy rules hold.")

    if args.matcher is None:
        return 0
    try:
        matcher = load_matcher(args.matcher)
        report = asyncio.run(evaluate_golden_set(golden, matcher, only=args.case))
    except (MatcherLoadError, ValueError) as error:
        print(f"\nCannot evaluate: {error}")
        return 2
    print()
    for line in render_report(report):
        print(line)
    return 0 if report.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
