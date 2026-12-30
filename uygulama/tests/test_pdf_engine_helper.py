"""``real_engine``: skip where the PDF engine is missing, fail there when CI requires it."""

import os
from collections.abc import Callable
from pathlib import Path

import pytest

from app.core.rendering import PdfEngineUnavailableError
from app.services.rendering.pdf import WeasyPrintEngine
from tests import pdf_engine


def missing() -> WeasyPrintEngine:
    raise PdfEngineUnavailableError("no pango")


def outcome_of(call: Callable[[], object]) -> str:
    """How ``call`` ends: ``skipped``, ``failed`` (with its message) or ``returned``.

    ``pytest.raises(pytest.fail.Exception)`` would let a *skip* pass through and turn the test
    into a skipped one: a test of the CI guard that skips instead of failing proves nothing.
    """
    try:
        call()
    except pytest.skip.Exception:
        return "skipped"
    except pytest.fail.Exception as error:
        return f"failed: {error}"
    return "returned"


def test_a_missing_engine_skips_the_test_on_a_developer_machine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(pdf_engine.REQUIRE_ENV, raising=False)
    monkeypatch.setattr(pdf_engine, "WeasyPrintEngine", missing)

    assert outcome_of(pdf_engine.real_engine) == "skipped"


def test_a_missing_engine_fails_the_run_when_ci_requires_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(pdf_engine.REQUIRE_ENV, "1")
    monkeypatch.setattr(pdf_engine, "WeasyPrintEngine", missing)

    outcome = outcome_of(pdf_engine.real_engine)

    assert outcome.startswith("failed: REQUIRE_PDF_ENGINE=1 requires the PDF engine")
    assert "no pango" in outcome


@pytest.mark.parametrize("value", ["", "0", "no", "true"])
def test_only_the_value_one_makes_the_engine_mandatory(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv(pdf_engine.REQUIRE_ENV, value)
    monkeypatch.setattr(pdf_engine, "WeasyPrintEngine", missing)

    assert outcome_of(pdf_engine.real_engine) == "skipped"


def test_a_working_engine_is_returned(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(pdf_engine.REQUIRE_ENV, raising=False)  # here a missing engine means skip

    try:
        engine = pdf_engine.real_engine()
    except pytest.skip.Exception:
        pytest.skip("no engine here")

    assert engine.version


def test_on_windows_the_msys2_libraries_are_found_without_a_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.rendering.windows_libraries import find_windows_libraries

    monkeypatch.delenv("WEASYPRINT_DLL_DIRECTORIES", raising=False)
    missing, there = str(tmp_path / "ucrt64"), str(tmp_path / "mingw64")
    (tmp_path / "mingw64").mkdir()

    assert find_windows_libraries((missing, there), windows=False) is None
    assert find_windows_libraries((missing, there), windows=True) == there
    assert os.environ["WEASYPRINT_DLL_DIRECTORIES"] == there
    monkeypatch.setenv("WEASYPRINT_DLL_DIRECTORIES", "D:\\\\own")
    assert find_windows_libraries((there,), windows=True) == "D:\\\\own"  # a set folder is kept
