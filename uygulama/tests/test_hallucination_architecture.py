"""The validator is deterministic and isolated: no model, no SDK, no optimizer."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN = {"openai", "httpx", "httpx2", "fastapi", "starlette", "streamlit", "numpy", "tenacity"}


def imports_of(folder: str) -> set[str]:
    found: set[str] = set()
    for path in (ROOT / folder).rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Import):
                found.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                found.add(node.module)
    return found


def test_the_validator_uses_no_model_sdk_or_web_framework() -> None:
    assert not {name.split(".")[0] for name in imports_of("app/services/hallucination")} & FORBIDDEN


def test_the_validator_never_imports_an_llm_provider_or_embeddings() -> None:
    names = imports_of("app/services/hallucination")

    assert not [
        n
        for n in names
        if n.startswith(("app.services.llm", "app.core.llm", "app.services.embeddings"))
    ]


def test_the_validator_is_independent_of_the_optimizer() -> None:
    names = imports_of("app/services/hallucination")

    assert not [n for n in names if n.startswith("app.services.optimization")]


def test_the_optimizer_depends_on_the_validator_not_the_other_way_round() -> None:
    assert "app.services.hallucination" in imports_of("app/services/optimization")


def test_the_errors_and_interface_are_in_the_core_without_service_code() -> None:
    assert not [n for n in imports_of("app/core/optimization") if n.startswith("app.services")]
