"""Which routes are behind the consent gate, and which are never behind it."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
ROUTES = ROOT / "app" / "api" / "routes"

# They process a candidate's CV, or what is made of it: no consent, no processing.
GATED = {
    "cv.py",
    "match.py",
    "match_mine.py",
    "match_saved.py",
    "jobs.py",
    "vault.py",
    "interview.py",
}
# A user must always reach these: who they are, their consent, their usage, the way out.
NEVER_GATED = {
    "auth.py",
    "consent.py",
    "usage.py",
    "users.py",
    "health.py",
    "unsubscribe.py",
    "legal.py",
    "site_forms.py",  # the contact form of the site: a visitor has no account
}


def annotation_names(path: Path) -> set[str]:
    """The names used in the annotations of the parameters of the route functions."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.AsyncFunctionDef | ast.FunctionDef):
            for argument in [*node.args.args, *node.args.kwonlyargs]:
                if argument.annotation is not None:
                    names |= {
                        n.id for n in ast.walk(argument.annotation) if isinstance(n, ast.Name)
                    }
    return names


@pytest.mark.parametrize("module", sorted(GATED))
def test_a_route_that_processes_a_cv_asks_for_a_consented_user(module: str) -> None:
    names = annotation_names(ROUTES / module)

    assert "ConsentedUserDep" in names
    assert "CurrentUserDep" not in names  # no route of the module can forget the gate


@pytest.mark.parametrize("module", sorted(NEVER_GATED))
def test_a_route_a_user_must_always_reach_is_never_behind_the_gate(module: str) -> None:
    assert "ConsentedUserDep" not in annotation_names(ROUTES / module)


def test_every_route_module_is_in_one_of_the_two_lists() -> None:
    """A new route module must be placed on one side on purpose, in a review."""
    modules = {p.name for p in ROUTES.glob("*.py") if p.name != "__init__.py"}

    assert modules == GATED | NEVER_GATED


def test_the_flag_is_read_in_one_place_to_refuse_and_in_the_service_to_report() -> None:
    """``user.consent_required`` is read by the gate (to refuse) and by the status (to report)."""
    readers = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "app").rglob("*.py")
        if ".consent_required" in path.read_text("utf-8")
    }

    assert readers == {"app/api/dependencies.py", "app/services/auth/service.py"}
