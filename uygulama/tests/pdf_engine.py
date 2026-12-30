"""The real PDF engine for tests, or a skip when this machine cannot load WeasyPrint.

WeasyPrint needs native libraries (Pango). Where they are missing (a developer machine that did not
install them), the tests that need a real PDF are skipped instead of failing: ``pip install`` alone
is not enough on Windows (see the README).

**Continuous integration must not skip them.** The ATS round trip is the proof that a template or
style change keeps the CV readable; set ``REQUIRE_PDF_ENGINE=1`` in the CI environment, and a
missing engine then fails the run instead of silently skipping the proof.
"""

import os

import pytest

from app.core.rendering import PdfEngineUnavailableError
from app.services.rendering.pdf import WeasyPrintEngine

REQUIRE_ENV = "REQUIRE_PDF_ENGINE"


def real_engine() -> WeasyPrintEngine:
    """A loaded WeasyPrint engine; if it cannot be loaded, skip the test (or fail it in CI)."""
    try:
        return WeasyPrintEngine()
    except PdfEngineUnavailableError as error:
        reason = f"the PDF engine is not available on this machine: {error.message[:160]}"
        if os.environ.get(REQUIRE_ENV) == "1":
            pytest.fail(f"{REQUIRE_ENV}=1 requires the PDF engine, but {reason}", pytrace=False)
        pytest.skip(reason)
