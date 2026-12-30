"""Delete the usage logs that are past their retention period (KVKK / GDPR storage limitation).

Usage (from the project root):

    python -m scripts.purge_retention             # delete what is older than MAX_RETENTION_DAYS
    python -m scripts.purge_retention --dry-run   # only count it

Run it every day. It is a separate process on purpose: it cannot slow down or crash the API, and a
second copy by mistake is harmless (a delete that finds nothing deletes nothing).

    Linux (cron, 03:15 every day):
        15 3 * * * cd /srv/cookiez && .venv/bin/python -m scripts.purge_retention

    Windows (Task Scheduler, every day at 03:15):
        schtasks /Create /SC DAILY /ST 03:15 /TN "cookiez-retention" ^
          /TR "cmd /c cd /d C:\\dev\\cookiez-s14 && .venv\\Scripts\\python ^
          -m scripts.purge_retention"

The period is ``MAX_RETENTION_DAYS`` (90 by default, never less than 31). The database must exist
and be migrated (``alembic upgrade head``). Nothing to delete is a normal result, not an error.

What it prints and logs is a count and the period: never an account id, a log id or a time.

Exit codes: 0 done (or nothing to do), 2 bad settings, 3 the database is not ready or not reachable.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence

from app.core.config import ConfigurationError, Settings, load_settings
from app.core.database import Database
from app.core.exceptions import DatabaseOperationError
from app.core.logging_config import configure_logging
from app.db.migrations import schema_status
from app.db.repositories import UsageLogRepository
from app.services.retention import RetentionService

EXIT_DONE, EXIT_BAD_SETTINGS, EXIT_DATABASE = 0, 2, 3


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="purge_retention", description="Delete usage logs past their retention period."
    )
    parser.add_argument("--dry-run", action="store_true", help="count what would be deleted")
    return parser.parse_args(argv)


async def _run(settings: Settings, *, dry_run: bool) -> tuple[int, str]:
    database = Database(settings)
    try:
        await database.check()
        status = await schema_status(database)
        if status != "current":
            return EXIT_DATABASE, f"the database schema is {status}: run  alembic upgrade head"
        days = settings.max_retention_days
        async with database.session() as session:
            service = RetentionService(
                UsageLogRepository(session),
                retention_days=days,
                batch_size=settings.retention_purge_batch_size,
            )
            if dry_run:
                count = await service.preview()
                return EXIT_DONE, f"{count} usage logs are older than {days} days (nothing deleted)"
            report = await service.purge()
        if report.deleted == 0:
            return EXIT_DONE, f"Nothing to delete: no usage log is older than {days} days"
        return EXIT_DONE, f"Deleted {report.deleted} usage logs older than {days} days"
    except DatabaseOperationError:
        return EXIT_DATABASE, "the database is not available or the delete failed"
    finally:
        await database.dispose()


def main(argv: Sequence[str] | None = None, *, settings: Settings | None = None) -> int:
    """Run the retention job. ``settings`` is for tests."""
    args = _arguments(argv)
    try:
        settings = settings or load_settings()
    except ConfigurationError as error:
        print(f"Settings are not valid:\n{error}", file=sys.stderr)
        return EXIT_BAD_SETTINGS
    configure_logging(settings.log_level)
    code, message = asyncio.run(_run(settings, dry_run=args.dry_run))
    print(message, file=sys.stderr if code else sys.stdout)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
