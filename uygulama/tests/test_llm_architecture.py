"""Architecture guards for the LLM layer.

These tests make the abstraction rules checkable: business code must use the
interface only, and no secret may be hardcoded.
"""

import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
ADAPTERS = {
    ROOT / "app" / "services" / "llm" / "openai_provider.py",
    ROOT / "app" / "services" / "embeddings" / "openai_provider.py",
}
SOURCE_DIRS = [ROOT / "app", ROOT / "scripts"]


def _python_files() -> list[Path]:
    return [path for directory in SOURCE_DIRS for path in sorted(directory.rglob("*.py"))]


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.add(node.module.split(".")[0])
    return modules


@pytest.mark.parametrize("path", _python_files(), ids=lambda p: str(p.relative_to(ROOT)))
def test_only_the_adapter_imports_the_openai_sdk(path: Path) -> None:
    if path in ADAPTERS:
        assert "openai" in _imported_modules(path)
    else:
        assert "openai" not in _imported_modules(path), f"{path} must not import openai"


def test_core_does_not_depend_on_services() -> None:
    for path in (ROOT / "app" / "core").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            assert not any(
                name.startswith("app.services") for name in names
            ), f"{path} must not import from app.services"


def test_importing_the_factory_does_not_load_the_openai_sdk() -> None:
    code = (
        "import sys; import app.core.llm; import app.services.llm; "
        "import app.core.embeddings; import app.core.matching; import app.services.embeddings; "
        "import app.core.scoring; import app.services.scoring; "
        "import app.core.decision; import app.services.decision; "
        "import app.core.optimization; import app.services.optimization; "
        "import app.services.hallucination; "
        "import app.core.uplift; import app.services.uplift; "
        "import app.core.cover_letter; import app.services.cover_letter; "
        "assert 'openai' not in sys.modules, 'openai was imported eagerly'"
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)

    assert result.returncode == 0, result.stderr


def test_no_hardcoded_api_keys_in_source() -> None:
    pattern = re.compile(r"sk-[A-Za-z0-9_-]{16,}")
    for path in _python_files():
        assert not pattern.search(path.read_text(encoding="utf-8")), f"possible key in {path}"
