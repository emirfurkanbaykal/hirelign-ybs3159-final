"""Open an account: the way to make the first one, because registration is closed by default.

Usage (from the project root):

    python -m scripts.create_user --username ayse
    python -m scripts.create_user --username ayse --plan pro --quota 2000000
    echo "a long password of your own" | python -m scripts.create_user \
        --username ayse --password-stdin

The password is asked for on the terminal (hidden, twice), or read from standard input with
``--password-stdin``. It is never an argument: an argument stays in the shell history and shows
in the list of processes. It is hashed (bcrypt) before the database sees it; this script prints
the id of the account and the user name, never the password or the hash.

The database must exist and be migrated (``alembic upgrade head``). The user name is a pseudonymous
handle: lowercase letters, digits, dots, dashes and underscores; never an e-mail address.

Exit codes: 0 done, 1 the user name is taken, 2 bad input or settings, 3 the database is not ready.
"""

import argparse
import asyncio
import getpass
import sys
from collections.abc import Callable, Sequence

from pydantic import SecretStr, ValidationError

from app.core.config import ConfigurationError, Settings, load_settings
from app.core.database import Database
from app.core.exceptions import BaseAppException, DatabaseOperationError, UsernameTakenError
from app.db.migrations import schema_status
from app.db.repositories import UserRepository
from app.schemas.accounts import UserCreate
from app.schemas.auth import RegisterRequest
from app.services.auth import AuthService, build_auth_components

EXIT_DONE, EXIT_TAKEN, EXIT_BAD_INPUT, EXIT_DATABASE = 0, 1, 2, 3


def _ask_for_a_password() -> str:
    first = getpass.getpass("Password: ")
    if getpass.getpass("Password again: ") != first:
        raise ValueError("the two passwords are not the same")
    return first


def _read_from_stdin() -> str:
    return sys.stdin.readline().rstrip("\r\n")


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="create_user", description="Open an account.")
    parser.add_argument("--username", required=True, help="a handle: a-z 0-9 . _ - (3-32), no @")
    parser.add_argument("--plan", default=UserCreate.model_fields["plan"].default)
    parser.add_argument("--quota", type=int, default=None, help="monthly token quota")
    parser.add_argument(
        "--password-stdin", action="store_true", help="read the password from standard input"
    )
    return parser.parse_args(argv)


def _report_validation(error: ValidationError) -> None:
    """What was wrong, never what was typed."""
    for problem in error.errors(include_input=False):
        field = ".".join(str(part) for part in problem["loc"]) or "input"
        print(f"  - {field}: {problem['msg']}", file=sys.stderr)


async def _create(
    settings: Settings, request: RegisterRequest, plan: str, quota: int | None
) -> tuple[int, str]:
    database = Database(settings)
    try:
        await database.check()
        status = await schema_status(database)
        if status != "current":
            return EXIT_DATABASE, f"the database schema is {status}: run  alembic upgrade head"
        async with database.session() as session:
            components = build_auth_components(settings)
            service = AuthService(
                UserRepository(session),
                components.hasher,
                components.tokens,
                policy_version=components.policy_version,
            )
            account = await service.create_account(request, plan=plan, monthly_token_quota=quota)
        return EXIT_DONE, f"Created account {account.id} (user name: {account.username})"
    except UsernameTakenError:
        return EXIT_TAKEN, "that user name is taken"
    except DatabaseOperationError:
        return EXIT_DATABASE, "the database is not available"
    finally:
        await database.dispose()


def main(
    argv: Sequence[str] | None = None,
    *,
    read_password: Callable[[], str] | None = None,
    settings: Settings | None = None,
) -> int:
    """Open the account the arguments describe. ``read_password`` and ``settings`` are for tests."""
    args = _arguments(argv)
    try:
        settings = settings or load_settings()
    except ConfigurationError as error:
        print(f"Settings are not valid:\n{error}", file=sys.stderr)
        return EXIT_BAD_INPUT
    reader = read_password or (_read_from_stdin if args.password_stdin else _ask_for_a_password)
    try:
        request = RegisterRequest(username=args.username, password=SecretStr(reader()))
        message_code, message = asyncio.run(_create(settings, request, args.plan, args.quota))
    except ValidationError as error:
        print("That account cannot be opened:", file=sys.stderr)
        _report_validation(error)
        return EXIT_BAD_INPUT
    except (ValueError, BaseAppException) as error:
        print(f"That account cannot be opened: {error}", file=sys.stderr)
        return EXIT_BAD_INPUT
    print(message, file=sys.stderr if message_code else sys.stdout)
    return message_code


if __name__ == "__main__":
    raise SystemExit(main())
