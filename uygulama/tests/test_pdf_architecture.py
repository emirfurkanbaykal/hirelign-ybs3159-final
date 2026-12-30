"""Architecture guards for PDF reading.

The PDF libraries may only be imported by the two adapter modules (the text extractor and the
inspector of PDFs the application makes), so the rest of the application (and every later card that
needs document text) depends on the ``PdfTextExtractor`` interface alone.
"""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
ADAPTERS = {
    ROOT / "app" / "services" / "pdf" / "pdfplumber_extractor.py",
    ROOT / "app" / "services" / "pdf" / "inspector.py",
}
PDF_LIBRARIES = {"pdfplumber", "pdfminer"}
SOURCE_FILES = sorted((ROOT / "app").rglob("*.py")) + sorted((ROOT / "scripts").rglob("*.py"))


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.add(node.module.split(".")[0])
    return modules


@pytest.mark.parametrize("path", SOURCE_FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_only_the_adapter_imports_the_pdf_libraries(path: Path) -> None:
    imported = _imported_modules(path) & PDF_LIBRARIES
    if path in ADAPTERS:
        assert imported == PDF_LIBRARIES
    else:
        assert not imported, f"{path} must not import {sorted(imported)}"


def test_importing_the_interface_and_factory_does_not_load_the_pdf_libraries() -> None:
    code = (
        "import sys; import app.core.pdf; import app.services.pdf; "
        "loaded = [m for m in ('pdfplumber', 'pdfminer') if m in sys.modules]; "
        "assert not loaded, f'eagerly imported: {loaded}'"
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)

    assert result.returncode == 0, result.stderr


def test_layout_and_normalization_are_pure_python() -> None:
    """Reading-order logic is testable without a PDF library."""
    for name in ("layout.py", "normalize.py", "validator.py"):
        imported = _imported_modules(ROOT / "app" / "services" / "pdf" / name)
        assert not imported & PDF_LIBRARIES
