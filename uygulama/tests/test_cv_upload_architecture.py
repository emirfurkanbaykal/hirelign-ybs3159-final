"""The shape of the CV upload path, enforced: who reads the body, who sees it, what is logged."""

import ast
from pathlib import Path

from tests.test_repository_architecture import imported, python_files

ROOT = Path(__file__).resolve().parent.parent
CV_PATH_FILES = (
    "app/api/uploads.py",
    "app/api/routes/cv.py",
    "app/services/cv/document.py",
    "app/services/cv/factory.py",
    "app/services/llm/metered.py",
    "app/services/pdf/pdfplumber_extractor.py",
)


def calls_in(path: str) -> list[ast.Call]:
    return [
        n for n in ast.walk(ast.parse((ROOT / path).read_text("utf-8"))) if isinstance(n, ast.Call)
    ]


def test_only_the_upload_reader_knows_how_a_multipart_body_is_cut_up() -> None:
    for path in python_files("app"):
        used = {name.split(".")[0] for name in imported(path)} & {"python_multipart", "multipart"}
        if path.as_posix().endswith("app/api/uploads.py"):
            assert used == {"python_multipart"}
        else:
            assert not used, path.as_posix()


# The one file on the path that logs: it says how big the document was, never what is in it.
LOGS_NUMBERS_ONLY = "app/services/pdf/pdfplumber_extractor.py"
COUNTING_CALLS = {"len", "int", "sum"}


def is_a_count(argument: ast.expr) -> bool:
    if isinstance(argument, ast.Call):
        return ast.unparse(argument.func) in COUNTING_CALLS
    if isinstance(argument, ast.Attribute):
        return argument.attr == "page_count"
    return False


def test_nothing_on_the_cv_path_prints_and_only_the_pdf_reader_logs_and_only_counts() -> None:
    for path in CV_PATH_FILES:
        names = {name.split(".")[0] for name in imported(ROOT / path)}
        calls = calls_in(path)
        assert not any(ast.unparse(call.func) == "print" for call in calls), path
        if path != LOGS_NUMBERS_ONLY:
            assert "logging" not in names, path  # no way to log at all
            continue
        logged = [c for c in calls if ast.unparse(c.func).startswith("logger.")]
        assert logged  # (it does log: the test is looking at something)
        for call in logged:
            assert all(is_a_count(argument) for argument in call.args[1:]), ast.unparse(call)


def test_the_cv_never_reaches_a_repository_the_cost_of_the_call_does() -> None:
    """The only database access here is the usage service, given numbers and codes."""
    for path in CV_PATH_FILES:
        touched = [n for n in imported(ROOT / path) if n.startswith(("app.db", "sqlalchemy"))]
        assert not touched, (path, touched)
    route = [ast.unparse(c.func) for c in calls_in("app/api/routes/cv.py")]
    assert "usage.track" in route and "read_upload" in route


def test_the_route_reads_the_body_only_after_the_user_and_the_cost_are_in_place() -> None:
    tree = ast.parse((ROOT / "app/api/routes/cv.py").read_text("utf-8"))
    function = next(
        n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "parse_cv"
    )
    parameters = [argument.arg for argument in function.args.args]
    order = [ast.unparse(call.func) for call in ast.walk(function) if isinstance(call, ast.Call)]

    assert parameters.index("user") < parameters.index("usage")  # the user is resolved first
    assert order.index("read_upload") < order.index("usage.track")  # the body, then the work


def test_the_usage_meter_and_the_metered_provider_know_no_database_and_no_web_framework() -> None:
    for path in ("app/core/usage.py", "app/services/llm/metered.py"):
        names = imported(ROOT / path)
        assert not [
            n for n in names if n.startswith(("app.db", "sqlalchemy", "fastapi", "starlette"))
        ]
