"""Alembic environment: the asynchronous engine, the URL from ``DATABASE_URL``, a privacy gate.

* The URL is a secret and never leaves ``DatabaseSettings``: it is not in ``alembic.ini`` and it is
  not logged here.
* The engine is the application's own (``app.core.database.create_engine``): asynchronous, with the
  same driver the application uses.
* ``assert_zero_data_retention`` runs before anything else: if the models could hold a candidate's
  data (a CV table, a text column, an e-mail), no migration is applied, whatever it says.
"""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy.engine import Connection

import app.db.models  # noqa: F401  (registers the tables in Base.metadata)
from app.core.config import load_database_settings
from app.core.database import Base, create_engine
from app.db.audit import assert_zero_data_retention

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata
assert_zero_data_retention(target_metadata)


def run_migrations_offline() -> None:
    """Write the SQL of the migrations instead of running it (``alembic upgrade head --sql``)."""
    context.configure(
        url=load_database_settings().database_url.get_secret_value(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _migrate(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        render_as_batch=True,  # SQLite cannot ALTER a table: batch mode rebuilds it
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = create_engine(load_database_settings(), for_migrations=True)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(_migrate)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
