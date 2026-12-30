"""The optimization code talks to the model only through the interface and stays separate."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN_SDK = {"openai", "httpx", "httpx2", "fastapi", "starlette", "streamlit", "numpy"}


def imports_of(folder: str) -> set[str]:
    found: set[str] = set()
    for path in (ROOT / folder).rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Import):
                found.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                found.add(node.module)
    return found


@pytest.mark.parametrize("folder", ["app/core/optimization", "app/services/optimization"])
def test_no_provider_sdk_or_web_framework_is_imported(folder: str) -> None:
    assert not {name.split(".")[0] for name in imports_of(folder)} & FORBIDDEN_SDK


def test_the_optimizer_uses_the_llm_interface_not_a_provider() -> None:
    names = imports_of("app/services/optimization")

    assert "app.core.llm" in names
    assert not [name for name in names if name.startswith("app.services.llm")]


def test_the_domain_contract_has_no_service_code() -> None:
    assert not [
        name for name in imports_of("app/core/optimization") if name.startswith("app.services")
    ]


def test_optimizing_is_separate_from_scoring_and_gating() -> None:
    names = imports_of("app/services/optimization")

    # It receives the ScoringResult (a schema); it neither scores nor decides who may optimize.
    assert not [
        name for name in names if name.startswith(("app.services.scoring", "app.services.decision"))
    ]
