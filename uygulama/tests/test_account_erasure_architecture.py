"""The shape of the erasure: one route, no way to name another account, and no soft delete."""

import ast
import inspect
from pathlib import Path

from app.api.routes import users
from app.db.repositories import UserRepository

ROOT = Path(__file__).resolve().parent.parent


def test_the_route_function_takes_the_token_user_and_the_service_and_nothing_else() -> None:
    """No path, query, header or body parameter: the account to erase cannot be named."""
    parameters = inspect.signature(users.delete_my_account).parameters

    assert list(parameters) == ["user", "service"]


def test_the_router_has_one_route_and_it_is_a_delete_of_me() -> None:
    routes = [(sorted(route.methods), route.path) for route in users.router.routes]  # type: ignore[attr-defined]

    # The career status, the end of the introduction, the profile, the copy of the data (right of
    # access), the erasure of the account, and the two
    # removals of what the person chose to keep.
    assert routes == [
        (["PUT"], "/api/v1/users/me/career"),
        (["PUT"], "/api/v1/users/me/onboarding"),
        (["GET"], "/api/v1/users/me"),
        (["GET"], "/api/v1/users/me/export"),
        (["DELETE"], "/api/v1/users/me"),
        (["DELETE"], "/api/v1/users/me/saved-cv"),
        (["DELETE"], "/api/v1/users/me/saved-jobs"),
        (["DELETE"], "/api/v1/users/me/alert"),
    ]


def test_the_route_and_the_service_import_no_database_library_and_no_model() -> None:
    for path in ("app/api/routes/users.py", "app/services/accounts/service.py"):
        tree = ast.parse((ROOT / path).read_text("utf-8"))
        modules = [
            node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
        ] + [
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        ]
        assert not [m for m in modules if m.startswith(("sqlalchemy", "app.db.models"))], path


def test_nothing_in_the_erasure_switches_an_account_off() -> None:
    """A soft delete (``is_active = False``) is not an erasure."""
    sources = [
        (ROOT / "app/services/accounts/service.py").read_text("utf-8"),
        (ROOT / "app/api/routes/users.py").read_text("utf-8"),
        inspect.getsource(UserRepository.erase),
    ]

    assert not [s for s in sources if "is_active" in s or "deleted_at" in s]


def test_the_erasure_issues_real_deletes_for_the_three_tables() -> None:
    source = inspect.getsource(UserRepository.erase)

    for model in ("UsageLog", "ApiKey", "User"):
        assert f"delete({model})" in source
