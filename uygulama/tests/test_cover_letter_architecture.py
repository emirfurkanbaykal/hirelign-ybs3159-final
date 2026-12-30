"""The cover letter code uses the validator through its interface and talks to no provider."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN = {"openai", "httpx", "httpx2", "fastapi", "starlette", "streamlit", "numpy"}


def imports_of(path: Path) -> set[str]:
    found: set[str] = set()
    files = [path] if path.is_file() else list(path.rglob("*.py"))
    for file in files:
        for node in ast.walk(ast.parse(file.read_text("utf-8"))):
            if isinstance(node, ast.Import):
                found.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                found.add(node.module)
    return found


def test_no_provider_sdk_or_web_framework_is_imported() -> None:
    for folder in ("app/services/cover_letter", "app/core/cover_letter"):
        assert not {n.split(".")[0] for n in imports_of(ROOT / folder)} & FORBIDDEN


def test_the_llm_is_used_through_its_interface() -> None:
    names = imports_of(ROOT / "app" / "services" / "cover_letter")

    assert "app.core.llm" in names and not [n for n in names if n.startswith("app.services.llm")]


def test_the_loop_uses_the_validator_through_the_core_interface() -> None:
    service = imports_of(ROOT / "app" / "services" / "cover_letter" / "service.py")

    assert "app.core.optimization" in service  # HallucinationGuard
    assert "app.services.hallucination" not in service  # the concrete validator is injected


def test_the_core_contract_has_no_service_code() -> None:
    assert not [
        n
        for n in imports_of(ROOT / "app" / "core" / "cover_letter")
        if n.startswith("app.services")
    ]
