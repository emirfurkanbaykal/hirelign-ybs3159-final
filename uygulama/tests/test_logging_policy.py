"""Static guard: log statements may only describe operations, never carry content.

The rules are checked on the source code so that a future change cannot quietly
start logging user data:

1. The first argument of every log call is a plain string literal (no f-strings,
   ``.format()``, ``%`` or concatenation that could embed data into the message).
2. ``exc_info`` and ``logger.exception`` are not used (tracebacks carry exception
   messages, which often contain the offending data).
3. Loggers are always created with ``logging.getLogger(__name__)``.
"""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LOG_METHODS = {"debug", "info", "warning", "error", "critical", "exception", "log"}
LOGGER_NAMES = {"logger", "log", "logging"}
FILES = sorted((ROOT / "app").rglob("*.py")) + sorted((ROOT / "scripts").rglob("*.py"))


def _log_calls(tree: ast.AST) -> list[tuple[ast.Call, str]]:
    """Return every log call together with the name of the logging method used."""
    calls: list[tuple[ast.Call, str]] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in LOG_METHODS
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in LOGGER_NAMES
        ):
            calls.append((node, node.func.attr))
    return calls


def _parse(path: Path) -> ast.AST:
    return ast.parse(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_log_calls_use_literal_messages(path: Path) -> None:
    for call, _ in _log_calls(_parse(path)):
        first = call.args[0] if call.args else None
        assert isinstance(first, ast.Constant) and isinstance(
            first.value, str
        ), f"{path}:{call.lineno}: log message must be a plain string literal"


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_log_calls_never_request_tracebacks(path: Path) -> None:
    for call, method in _log_calls(_parse(path)):
        assert method != "exception", f"{path}:{call.lineno}: use logger.error, no traceback"
        keywords = {kw.arg for kw in call.keywords}
        assert not keywords & {"exc_info", "stack_info"}, f"{path}:{call.lineno}: no tracebacks"


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_loggers_are_created_with_module_name(path: Path) -> None:
    for node in ast.walk(_parse(path)):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "getLogger"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "logging"
            and path.name != "logging_config.py"
        ):
            assert (
                len(node.args) == 1
                and isinstance(node.args[0], ast.Name)
                and node.args[0].id == "__name__"
            ), f"{path}:{node.lineno}: use logging.getLogger(__name__)"


def test_policy_detects_a_violation() -> None:
    bad = ast.parse('logger.info(f"cv text: {text}")\nlogger.error("x", exc_info=True)')

    calls = _log_calls(bad)

    assert len(calls) == 2
    assert not isinstance(calls[0][0].args[0], ast.Constant)
    assert {kw.arg for kw in calls[1][0].keywords} == {"exc_info"}
