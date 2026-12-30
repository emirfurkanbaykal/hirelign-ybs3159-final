"""Each operation that searches the web gives the search its meter: those tokens are billed too."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CALLERS = ("app/api/routes/jobs.py", "app/api/routes/vault.py", "app/services/alerts/scheduler.py")


@pytest.mark.parametrize("path", CALLERS)
def test_the_web_search_reports_to_the_meter_of_the_operation(path: str) -> None:
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "build_job_search"
    ]
    assert calls
    for call in calls:
        given = {keyword.arg: keyword.value for keyword in call.keywords}
        assert isinstance(given.get("meter"), ast.Name), f"{path}: the search has no meter"
