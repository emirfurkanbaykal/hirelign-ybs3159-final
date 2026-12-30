"""The guardrails of authentication, enforced: who sees a password, what is logged, what is open."""

import ast
import importlib
import inspect
import pkgutil
import re
import tokenize
import uuid
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from pydantic import BaseModel, SecretStr

import app.schemas
from app.main import create_app
from tests.test_db_app import UNREACHABLE, settings_for
from tests.test_repository_architecture import imported, python_files

ROOT = Path(__file__).resolve().parent.parent
LOGIN = "/api/v1/auth/login"
THIRD_PARTY = ("bcrypt", "jwt", "passlib", "jose", "python_jose")


# === every route is closed unless it is on the short list of open ones ==============


# What anyone may call without a token. Adding a route here is a decision, made in a review.
OPEN_ROUTES = {
    ("GET", "/health"),
    ("GET", "/health/ready"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/register"),
    # Opened from a mailbox: a signed token that can only switch the e-mails of an alert off.
    ("GET", "/api/v1/unsubscribe"),
    # An account with an e-mail address or Google: the person has no token yet. Each answers the
    # same whether or not the address has an account, and each is limited (``RateLimiter``).
    ("GET", "/api/v1/auth/config"),
    ("POST", "/api/v1/auth/signup"),
    ("GET", "/api/v1/auth/verify"),
    ("POST", "/api/v1/auth/resend"),
    ("POST", "/api/v1/auth/forgot"),
    ("POST", "/api/v1/auth/reset"),
    ("POST", "/api/v1/auth/google"),
    # The facts of the privacy notice: shown before a person signs in or signs up.
    ("GET", "/api/v1/legal"),
    # The contact form of the public site: a visitor has no account. Limited per address.
    ("POST", "/api/v1/site/contact"),
}


def operations(app: FastAPI) -> list[tuple[str, str]]:
    """Every (method, path) the application serves, from its public description."""
    return sorted(
        (method.upper(), path)
        for path, item in app.openapi()["paths"].items()
        for method in item
        if method in {"get", "post", "put", "patch", "delete"}
    )


def call_without_a_token(client: TestClient, method: str, path: str) -> Response:
    filled = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)  # a path parameter gets some value
    return client.request(method, filled)


def test_every_route_refuses_a_request_without_a_token_except_the_open_ones() -> None:
    """Black box: what the application does, not how it is built (that changes with FastAPI)."""
    app = create_app(settings_for(UNREACHABLE))  # no database: a guarded route must not need one
    client = TestClient(app)

    answers = {(m, p): call_without_a_token(client, m, p) for m, p in operations(app)}

    open_ones = {key for key, response in answers.items() if response.status_code != 401}
    unexpected = sorted(open_ones - OPEN_ROUTES)
    assert open_ones == OPEN_ROUTES, f"routes anyone can call: {unexpected}"
    for key, response in answers.items():
        if key not in OPEN_ROUTES:
            assert response.json()["code"] == "not_authenticated", key
            assert response.headers["www-authenticate"] == "Bearer", key


def test_the_routes_that_need_a_token_are_the_ones_the_documentation_marks() -> None:
    app = create_app(settings_for(UNREACHABLE))
    client = TestClient(app)
    marked = {
        (method.upper(), path)
        for path, item in app.openapi()["paths"].items()
        for method, operation in item.items()
        if "security" in operation
    }
    refused = {
        key for key in operations(app) if call_without_a_token(client, *key).status_code == 401
    }

    assert marked == refused and marked


def test_there_are_routes_to_check_at_all() -> None:
    """The control of the two tests above: a scan that finds nothing proves nothing."""
    found = operations(create_app(settings_for(UNREACHABLE)))

    assert len(found) >= 7 and ("GET", "/api/v1/auth/me") in found and ("POST", LOGIN) in found


# === the cryptography has one home ==================================================


def test_only_the_security_module_imports_the_password_and_token_libraries() -> None:
    for path in python_files("app") + python_files("scripts"):
        used = {name.split(".")[0] for name in imported(path)} & {"bcrypt", "jwt"}
        if path.as_posix().endswith("app/core/security.py"):
            assert used == {"bcrypt", "jwt"}
        else:
            assert not used, f"{path.as_posix()} imports {used}"


def test_the_two_libraries_that_do_not_work_or_are_not_kept_up_are_not_used() -> None:
    for path in python_files("app") + python_files("scripts") + python_files("tests"):
        if path == Path(__file__):
            continue
        names = {name.split(".")[0] for name in imported(path)}
        assert not names & {"passlib", "jose"}, path.as_posix()


def test_the_security_module_is_pure_it_knows_no_database_no_web_framework_no_service() -> None:
    names = imported(ROOT / "app" / "core" / "security.py")

    forbidden = ("fastapi", "starlette", "sqlalchemy", "app.db", "app.services", "app.api")
    assert not [n for n in names if n.startswith(forbidden)]
    assert "app.core.security" not in {n for p in python_files("app/db") for n in imported(p)}


def test_the_dependencies_are_pinned_and_the_dead_one_is_absent() -> None:
    requirements = (ROOT / "requirements.txt").read_text("utf-8").lower()

    for pinned in ("bcrypt==", "pyjwt==", "python-multipart=="):
        assert re.search(rf"^{re.escape(pinned)}\d", requirements, re.M), pinned
    assert "passlib" not in requirements and "python-jose" not in requirements


# === a password is a secret in every type it travels in =============================


def schema_models() -> list[type[BaseModel]]:
    models: list[type[BaseModel]] = []
    for module_info in pkgutil.iter_modules(app.schemas.__path__):
        module = importlib.import_module(f"app.schemas.{module_info.name}")
        models += [
            member
            for _, member in inspect.getmembers(module, inspect.isclass)
            if issubclass(member, BaseModel) and member.__module__ == module.__name__
        ]
    return models


def test_every_field_that_holds_a_password_is_a_secret_or_a_hash() -> None:
    # has_password: a yes/no for the profile page (show the change-password form or not).
    allowed_plain = {"password_hash", "password_changed_at", "has_password"}
    found = []
    for model in schema_models():
        for name, field in model.model_fields.items():
            if "password" not in name or name in allowed_plain:
                continue
            found.append(f"{model.__name__}.{name}")
            assert field.annotation is SecretStr, f"{model.__name__}.{name} is {field.annotation}"

    assert found  # there are such fields, and they were all looked at


def test_no_schema_can_return_a_password_or_a_hash_to_a_client() -> None:
    returned = (
        "UserRead",
        "ApiKeyRead",
        "UsageLogRead",
        "CurrentUser",
        "TokenResponse",
        "UsageSummary",
    )
    models = {model.__name__: model for model in schema_models()}

    for name in returned:
        fields = set(models[name].model_fields)
        assert not {f for f in fields if "password" in f or "hash" in f}, name


def code_names(path: Path) -> set[str]:
    """The names a file uses in its code (not in comments or docstrings)."""
    with path.open("rb") as handle:
        return {t.string for t in tokenize.tokenize(handle.readline) if t.type == tokenize.NAME}


def test_the_repositories_and_the_models_know_a_password_only_as_a_hash() -> None:
    for path in python_files("app/db/repositories") + [ROOT / "app" / "db" / "models.py"]:
        names = {name for name in code_names(path) if "password" in name.lower()}
        assert names <= {"password_hash", "password_changed_at"}, (path.name, names)


# === what is logged =================================================================

LOG_METHODS = {"debug", "info", "warning", "error", "exception", "critical", "log"}
SECRET_WORDS = re.compile(
    r"password|passwd|token|secret|authorization|username|credential|hash|bearer", re.I
)
LOGGING_FILES = (
    "app/core/security.py",
    "app/services/auth/service.py",
    "app/services/auth/factory.py",
    "app/api/dependencies.py",
    "app/api/routes/auth.py",
    "app/api/routes/usage.py",
    "app/services/usage/service.py",
)


def log_calls(path: Path) -> list[ast.Call]:
    calls = []
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in LOG_METHODS
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in {"logger", "logging", "log"}
        ):
            calls.append(node)
    return calls


def test_a_log_line_is_given_codes_and_ids_never_a_password_a_token_or_a_name() -> None:
    counts: dict[str, int] = {}
    for name in LOGGING_FILES:
        for call in log_calls(ROOT / name):
            counts[name] = counts.get(name, 0) + 1
            assert not any(
                isinstance(arg, ast.JoinedStr) for arg in call.args
            ), f"{name}: an f-string"
            for argument in call.args[1:]:  # the first is the fixed text of the message
                assert not SECRET_WORDS.search(
                    ast.unparse(argument)
                ), f"{name}: {ast.unparse(call)}"

    # the scan really looked at the log calls of authentication (and the pure module has none)
    assert (
        counts.get("app/services/auth/service.py", 0) >= 6
        and counts.get("app/api/dependencies.py", 0) >= 1
    )
    assert "app/core/security.py" not in counts


def test_a_log_message_names_the_event_and_the_codes_and_nothing_else() -> None:
    for name in LOGGING_FILES:
        for call in log_calls(ROOT / name):
            message = call.args[0]
            assert isinstance(message, ast.Constant) and isinstance(message.value, str)
            keys = re.findall(r"(\w+)=%", message.value)
            assert set(keys) <= {"user_id", "reason", "error_type", "repository", "operation"}, (
                name,
                keys,
            )


def test_the_script_prints_the_id_and_the_name_and_never_a_password() -> None:
    tree = ast.parse((ROOT / "scripts" / "create_user.py").read_text("utf-8"))
    printed = [
        ast.unparse(node)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "print"
    ]

    assert printed and not [
        p
        for p in printed
        if re.search(r"password|hash", p, re.I) and "Password" not in p.split("(")[0]
    ]
    assert not [p for p in printed if "request.password" in p or "get_secret_value" in p]
