"""The match endpoints are orchestrators: what that means, enforced in the code."""

import ast
from pathlib import Path

from tests.test_repository_architecture import imported, python_files

ROOT = Path(__file__).resolve().parent.parent
ROUTE = "app/api/routes/match.py"
# The services of Sprint 2 and 3 are wired in ``app.services.match``: a route knows none of them.
SERVICES_A_ROUTE_MUST_NOT_KNOW = (
    "app.services.scoring",
    "app.services.skills",
    "app.services.optimization",
    "app.services.hallucination",
    "app.services.uplift",
    "app.services.cover_letter",
    "app.services.job_posting",
    "app.services.embeddings",
    "app.services.decision",
    "app.services.pdf",
)


def route_functions() -> list[ast.AsyncFunctionDef]:
    tree = ast.parse((ROOT / ROUTE).read_text("utf-8"))
    return [n for n in tree.body if isinstance(n, ast.AsyncFunctionDef)]


def test_a_route_wires_services_and_knows_none_of_their_insides() -> None:
    names = imported(ROOT / ROUTE)

    assert not [n for n in names if n.startswith(SERVICES_A_ROUTE_MUST_NOT_KNOW)]
    assert "app.services.match" in names and "app.services.usage" in names
    assert not [n for n in names if n.startswith(("sqlalchemy", "app.db"))]


def test_a_route_has_no_logic_of_its_own() -> None:
    """No branch, loop, handler or condition: only with-blocks, calls, assignments and a return."""
    functions = route_functions()

    assert {f.name for f in functions} == {"analyze_match", "optimize_match"}
    for function in functions:
        for node in ast.walk(function):
            assert not isinstance(
                node, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.BoolOp, ast.IfExp)
            ), f"{function.name}: {type(node).__name__}"


def test_ai_failures_are_masked_outside_the_usage_record_so_the_real_cause_is_logged() -> None:
    for function in route_functions():
        outer = next(n for n in function.body if isinstance(n, ast.With))
        assert ast.unparse(outer.items[0].context_expr) == "masked_ai_failures()"
        inner = next(n for n in outer.body if isinstance(n, ast.AsyncWith))
        assert ast.unparse(inner.items[0].context_expr).startswith("usage.track(")
        assert any(
            isinstance(n, ast.With)
            and ast.unparse(n.items[0].context_expr).startswith("time_limit(")
            for n in inner.body
        )  # and the deadline is inside the record: a timeout is logged as one


def test_each_route_names_its_operation_and_meters_the_model_for_the_call() -> None:
    source = (ROOT / ROUTE).read_text("utf-8")

    assert 'usage.track("match_analyze", user.id)' in source
    assert 'usage.track("match_optimize", user.id, crm_source="web")' in source
    assert source.count("MeteredLLMProvider(llm, meter)") == 2


def test_the_match_services_know_no_database_no_web_framework_and_log_nothing() -> None:
    for path in python_files("app/services/match"):
        names = imported(path)
        assert not [
            n for n in names if n.startswith(("sqlalchemy", "app.db", "fastapi", "starlette"))
        ], path.name
        assert "logging" not in names, path.name


def test_the_independent_steps_run_together_with_asyncio_gather() -> None:
    assert "asyncio.gather" in (ROOT / "app/services/match/concurrent.py").read_text("utf-8")
    for name in ("analyzer.py", "optimizer.py"):
        assert "gather_pair(" in (ROOT / "app/services/match" / name).read_text("utf-8"), name


def test_the_guards_log_codes_and_type_names_only() -> None:
    tree = ast.parse((ROOT / "app/api/guards.py").read_text("utf-8"))
    calls = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.Call) and ast.unparse(n.func).startswith("logger.")
    ]  # fmt: skip

    assert len(calls) == 2
    for call in calls:
        for argument in call.args[1:]:
            assert ast.unparse(argument) in {"type(error).__name__", "error.code"}


def test_the_optimizer_never_reads_a_score_from_its_input() -> None:
    """Its only inputs are a CV and a posting: a score has no parameter to arrive in."""
    tree = ast.parse((ROOT / "app/services/match/optimizer.py").read_text("utf-8"))
    method = next(
        n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == "optimize"
    )
    parameters = {a.arg for a in [*method.args.args, *method.args.kwonlyargs]}

    assert parameters == {"self", "cv", "job", "company_name", "language", "as_of"}
